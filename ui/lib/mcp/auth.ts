import 'server-only';
import { importPKCS8, SignJWT } from 'jose';

export const MCP_ISSUER = 'urn:notpatrick:client';
export const MCP_AUDIENCE = 'urn:notpatrick:server';

/**
 * Sign the bearer token the MCP server expects (RS256, valid one minute).
 *
 * @param encodedKey base64-encoded PKCS8 PEM private key (`MCP_PRIVATE_KEY`).
 */
export async function createAuthToken(
  encodedKey: string | undefined = process.env.MCP_PRIVATE_KEY,
): Promise<string> {
  if (!encodedKey?.trim()) {
    throw new Error('MCP_PRIVATE_KEY is not set.');
  }

  let privateKey: Awaited<ReturnType<typeof importPKCS8>>;
  try {
    const pem = Buffer.from(encodedKey, 'base64').toString('utf8');
    privateKey = await importPKCS8(pem, 'RS256');
  } catch {
    // Never include the key or the parser message: they may leak key material.
    throw new Error('MCP_PRIVATE_KEY is not a base64-encoded PKCS8 PEM key.');
  }

  return new SignJWT({})
    .setProtectedHeader({ alg: 'RS256' })
    .setIssuedAt()
    .setIssuer(MCP_ISSUER)
    .setAudience(MCP_AUDIENCE)
    .setExpirationTime('1m')
    .sign(privateKey);
}
