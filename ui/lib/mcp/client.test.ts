import { describe, expect, it } from 'vitest';
import { extractToolPayload, McpToolError, withTimeout } from './client';

describe('extractToolPayload', () => {
  it('prefers structuredContent', () => {
    const result = {
      content: [{ type: 'text', text: '{"a":2}' }],
      structuredContent: { a: 1 },
    };
    expect(extractToolPayload('tool', result)).toEqual({ a: 1 });
  });

  it('unwraps a FastMCP result wrapper around JSON text', () => {
    const result = { structuredContent: { result: '{"a":3}' } };
    expect(extractToolPayload('tool', result)).toEqual({ a: 3 });
  });

  it('unwraps a FastMCP result wrapper around a list', () => {
    const result = { structuredContent: { result: [1, 2] } };
    expect(extractToolPayload('tool', result)).toEqual([1, 2]);
  });

  it('falls back to parsing the JSON text', () => {
    const result = { content: [{ type: 'text', text: '{"a":2}' }] };
    expect(extractToolPayload('tool', result)).toEqual({ a: 2 });
  });

  it('skips non-text content when looking for the JSON text', () => {
    const result = {
      content: [
        { type: 'image', data: 'x', mimeType: 'image/png' },
        { type: 'text', text: '[1,2]' },
      ],
    };
    expect(extractToolPayload('tool', result)).toEqual([1, 2]);
  });

  it('throws McpToolError with the server message when isError is set', () => {
    const result = {
      isError: true,
      content: [{ type: 'text', text: 'Podcast introuvable' }],
    };
    expect(() => extractToolPayload('episode_detail', result)).toThrow(
      McpToolError,
    );
    expect(() => extractToolPayload('episode_detail', result)).toThrow(
      /episode_detail.*Podcast introuvable/,
    );
  });

  it('throws a plain error when the text is not JSON', () => {
    const result = { content: [{ type: 'text', text: 'bonjour' }] };
    expect(() => extractToolPayload('tool', result)).toThrow(/not JSON/);
    expect(() => extractToolPayload('tool', result)).not.toThrow(McpToolError);
  });

  it('throws when there is nothing to read', () => {
    expect(() => extractToolPayload('tool', { content: [] })).toThrow(
      /no content/,
    );
    expect(() => extractToolPayload('tool', null)).toThrow(/no content/);
  });
});

describe('withTimeout', () => {
  it('returns the value when the work finishes in time', async () => {
    await expect(withTimeout(Promise.resolve(7), 50, 'x')).resolves.toBe(7);
  });

  it('rejects when the work takes too long', async () => {
    const never = new Promise<number>(() => undefined);
    await expect(withTimeout(never, 10, 'MCP call')).rejects.toThrow(
      /MCP call timed out after 10 ms/,
    );
  });

  it('passes the original failure through', async () => {
    await expect(
      withTimeout(Promise.reject(new Error('boom')), 50, 'x'),
    ).rejects.toThrow('boom');
  });
});
