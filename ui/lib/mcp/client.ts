import { createMCPClient, type MCPClient } from '@ai-sdk/mcp';
import { createAuthToken } from './auth';

/** The tool ran and answered with an error (unknown podcast, bad argument…). */
export class McpToolError extends Error {
  readonly tool: string;

  constructor(tool: string, message: string) {
    super(`MCP tool ${tool} failed: ${message}`);
    this.name = 'McpToolError';
    this.tool = tool;
  }
}

type ToolContent = { type?: unknown; text?: unknown };

function firstText(result: Record<string, unknown>): string | undefined {
  const content = Array.isArray(result.content) ? result.content : [];
  const part = (content as ToolContent[]).find(
    (item) => item?.type === 'text' && typeof item.text === 'string',
  );
  return part?.text as string | undefined;
}

/**
 * Read the data of a tool result: `structuredContent` when the server sends
 * it, otherwise the JSON carried in the first text part.
 */
export function extractToolPayload(tool: string, result: unknown): unknown {
  const record =
    typeof result === 'object' && result !== null
      ? (result as Record<string, unknown>)
      : {};
  const text = firstText(record);

  if (record.isError === true) {
    throw new McpToolError(tool, text ?? 'unknown error');
  }
  if (record.structuredContent !== undefined) {
    return record.structuredContent;
  }
  if (text === undefined) {
    throw new Error(`MCP tool ${tool} returned no content.`);
  }
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(`MCP tool ${tool} returned text that is not JSON.`);
  }
}

/** Longest a page waits for the MCP server before showing the error page. */
const MCP_TIMEOUT_MS = 20_000;

/** Reject when `work` has not settled after `ms`. */
export async function withTimeout<T>(
  work: Promise<T>,
  ms: number,
  label: string,
): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(
      () => reject(new Error(`${label} timed out after ${ms} ms`)),
      ms,
    );
  });
  try {
    return await Promise.race([work, timeout]);
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Open an SSE client, run the callback, always close. The token lives one
 * minute, so a client is opened per request and never kept.
 */
export async function withMcpClient<T>(
  run: (client: MCPClient) => Promise<T>,
): Promise<T> {
  const url = process.env.MCP_SERVER_URL?.trim();
  if (!url) {
    throw new Error('MCP_SERVER_URL is not set.');
  }
  const token = await createAuthToken();
  const client = await withTimeout(
    createMCPClient({
      transport: {
        type: 'sse',
        url,
        headers: { Authorization: `Bearer ${token}` },
      },
    }),
    MCP_TIMEOUT_MS,
    'MCP connection',
  );
  try {
    return await withTimeout(run(client), MCP_TIMEOUT_MS, 'MCP call');
  } finally {
    // A failed close must not replace the result or the real error.
    await client.close().catch((error: unknown) => {
      console.warn('MCP client close failed:', error);
    });
  }
}

export type ToolCaller = (
  name: string,
  args: Record<string, unknown>,
) => Promise<unknown>;

/** Call one tool and return its data. */
export const callMcpTool: ToolCaller = (name, args) =>
  withMcpClient(async (client) =>
    extractToolPayload(name, await client.callTool({ name, arguments: args })),
  );
