# Starport native-file compatibility gate (review only)

Status: unregistered, undeployed. This branch is a platform compatibility investigation, not a transfer service. Do not use production files, private configuration, credentials, databases or the unreleased host source archive as fixtures.

## Existing baseline

The existing Starport owner-only web archive UI and signed upload protocol already provide private object storage. The MCP route currently advertises tools and returns text/structured JSON; it does not declare native file parameters. Preserve these boundaries. No new R2 account or storage is needed to test the ChatGPT interface.

Official reference: https://developers.openai.com/plugins/reference (File APIs / Define file inputs).
Native file inputs declare four properties, requiring only file_id and download_url, and list their top-level field in openai/fileParams. Widget file helpers do not, by themselves, establish that an arbitrary server-side file can become a model workspace file. Tool results must be validated on the actual host.

## First acceptance gate: synthetic fixture only

Use a freshly created file containing exactly the UTF-8 bytes of "Starport native file probe v1\n" in a separate owner-controlled test environment. The descriptor below is an example for compatibility review, not a registered tool. The handler must not accept arbitrary destinations, read server files, write persistent objects, or return credentials/URLs. No general transfer access is granted by this probe.

```json
{
  "name": "starport_native_file_probe",
  "description": "Test a designated synthetic file's native attachment delivery; returns only size and SHA256.",
  "inputSchema": {
    "type": "object",
    "properties": {
      "file": {
        "type": "object",
        "properties": {
          "file_id": {"type":"string"},
          "download_url": {"type":"string"},
          "mime_type": {"type":"string"},
          "file_name": {"type":"string"}
        },
        "required": ["file_id", "download_url"],
        "additionalProperties": false
      }
    },
    "required": ["file"],
    "additionalProperties": false
  },
  "_meta": {"openai/fileParams": ["file"]},
  "annotations": {
    "readOnlyHint": true,
    "destructiveHint": false,
    "openWorldHint": false
  }
}
```

Before a real probe, establish the supported host-issued file authorization and trusted fetch origin contract. Do not trust a model-supplied URL merely because it parses as HTTPS. Require owner authentication, platform authorization, bounded reads, no redirect to unapproved origins and sanitized diagnostics. If the platform cannot establish authorized file provenance, stop. No generic URL-fetch tool is proposed.

### Real validation (not yet performed)

1. In the existing supported Sites development environment, use its documented test/scan mechanism to validate the descriptor and file schema; do not deploy to production.
2. Deliver the designated synthetic file through the host's native attachment mechanism. Confirm actual byte length and SHA256 at the receiving side. Record only non-secret receipts.
3. Independently establish the supported mechanism for exporting a synthetic file from a tool result into ChatGPT's file/workspace facilities. Verify the actual file is materialized and can be read by the model's working environment, not merely shown as a web link or represented as text.
4. Verify denial for unauthorized callers and non-designated fixtures. If native output is unsupported, report that explicitly and retain the original owner-only web download.
5. Only after both directions are demonstrated, review a separate scoped exchange-area design with explicit owner approval, immutable file IDs, byte ceilings, integrity checks, expiry, and no arbitrary production paths or overwrite. Existing filters and approvals remain effective; this work must not retrieve previously filtered source content or bypass existing safety decisions.

Cloudflare account access is not evidence of access to a Sites-managed bucket. The original private storage is already reachable through its owner page; do not create a second bucket merely to test this contract.

No endpoint, transport, plugin registration, permission change or production deployment is included in this review branch.
