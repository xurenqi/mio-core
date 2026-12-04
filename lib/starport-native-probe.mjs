// Isolated compatibility probe. Not registered in the production MCP router.
const fixture = new TextEncoder().encode('Starport native file probe v1\n');
export const nativeProbeTool = {
  name: 'starport_native_file_probe',
  description: 'Verify one designated synthetic attachment; return size and SHA256 only.',
  inputSchema: {
    type: 'object', additionalProperties: false, required: ['file'],
    properties: {file: {type: 'object', additionalProperties: false,
      required: ['file_id', 'download_url'], properties: {
        file_id: {type: 'string'}, download_url: {type: 'string'},
        mime_type: {type: 'string'}, file_name: {type: 'string'}
      }}}
  },
  _meta: {'openai/fileParams': ['file']},
  annotations: {readOnlyHint: true, destructiveHint: false, openWorldHint: false}
};
const fail = code => ({ok: false, code});
// The host must supply an authenticated, fixture-bound reader. This module never
// fetches a URL, grants access, or reads a filesystem path itself.
export async function verifyNativeProbe(args, {ownerVerified, designatedId, readAuthorizedFixture} = {}) {
  if (ownerVerified !== true) return fail('owner_required');
  if (typeof designatedId !== 'string' || !designatedId || typeof readAuthorizedFixture !== 'function') return fail('host_unavailable');
  const f = args?.file;
  if (!args || Object.keys(args).length !== 1 || !f || typeof f !== 'object' || Array.isArray(f) ||
      Object.keys(f).some(k => !['file_id','download_url','mime_type','file_name'].includes(k)) ||
      Object.values(f).some(v => typeof v !== 'string' || v.length > 4096) ||
      !f.file_id || !f.download_url) return fail('invalid_arguments');
  if (f.file_id !== designatedId) return fail('fixture_not_designated');
  let bytes;
  try {
    // The trusted host must resolve this ID itself; never follow args.download_url.
    bytes = await readAuthorizedFixture(designatedId, fixture.length + 1);
  } catch { return fail('host_read_failed'); }
  if (!(bytes instanceof Uint8Array) || bytes.length !== fixture.length ||
      bytes.some((v,i) => v !== fixture[i])) return fail('fixture_mismatch');
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  return {ok: true, bytes: bytes.length, sha256: Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,'0')).join('')};
}
