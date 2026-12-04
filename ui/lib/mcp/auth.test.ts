import { exportPKCS8, generateKeyPair, jwtVerify } from 'jose';
import { describe, expect, it } from 'vitest';
import { createAuthToken, MCP_AUDIENCE, MCP_ISSUER } from './auth';

async function makeKey() {
  const { privateKey, publicKey } = await generateKeyPair('RS256', {
    extractable: true,
  });
  const pem = await exportPKCS8(privateKey);
  return { encoded: Buffer.from(pem, 'utf8').toString('base64'), publicKey };
}

describe('createAuthToken', () => {
  it('signs a one-minute RS256 token the server can verify', async () => {
    const { encoded, publicKey } = await makeKey();
    const token = await createAuthToken(encoded);
    const { payload, protectedHeader } = await jwtVerify(token, publicKey, {
      issuer: MCP_ISSUER,
      audience: MCP_AUDIENCE,
    });
    expect(protectedHeader.alg).toBe('RS256');
    expect((payload.exp ?? 0) - (payload.iat ?? 0)).toBe(60);
  });

  it('fails clearly when the key is missing', async () => {
    await expect(createAuthToken(undefined)).rejects.toThrow(/MCP_PRIVATE_KEY/);
    await expect(createAuthToken('  ')).rejects.toThrow(/MCP_PRIVATE_KEY/);
  });

  it('fails clearly when the key is not a base64 PKCS8 PEM', async () => {
    await expect(createAuthToken('not-a-key')).rejects.toThrow(
      /MCP_PRIVATE_KEY/,
    );
  });
});
