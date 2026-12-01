# Storage Module

## Purpose

Provides an abstraction layer for file storage operations, supporting both local filesystem and cloud storage (DigitalOcean Spaces via S3-compatible API).

This module is a dependency for pipeline stages that need to write transcripts and other artifacts without hardcoding storage backends.

## Architecture

### Base Class

- **`BaseStorage`** (`base.py`): Abstract base class defining the storage interface

### Implementations

#### LocalStorage (`local.py`)

- Creates workspace directories under `data/transcripts/episode_{id:03d}/` (current implementation)
- Writes files to local filesystem
- Returns absolute file paths

#### CloudStorage (`cloud.py`)

- Uses boto3 S3 client with custom endpoint, path-style addressing, region from `BUCKET_REGION` (default `ams3`)
- Works with any S3-compatible provider (DigitalOcean Spaces, Supabase Storage, Cloudflare R2)
- Uses temporary files in `proc/` directory for uploads
- Returns object URLs instead of paths: `{BUCKET_ENDPOINT}/{BUCKET_NAME}/{key}`.
  These identify an object for this client; they are not guaranteed to be public HTTP links.
- `object_url(key)` builds that URL, `key_from_url(url)` reverses it, `object_exists(key)` checks a full key
- `key_from_url` also accepts the legacy virtual-hosted form `https://{bucket}.{host}/{key}` on
  **any host**: URLs stored before a provider change still resolve, provided the keys were kept.
  `{bucket}` is `BUCKET_NAME` or one of `BUCKET_LEGACY_NAMES` (comma-separated, optional): set it
  when the bucket was renamed with the provider. The object is always read from `BUCKET_NAME`.
- Workspace is currently static `transcripts/` (episode_id ignored)

## Core Methods

### `create_episode_workspace(episode_id: Optional[int]) -> str`

- **Local**: Creates `data/transcripts/episode_{id:03d}/`
- **Cloud**: Returns static `transcripts/`

### `save_file(workspace: str, filename: str, content: str) -> str`

- **Local**: Writes to filesystem, returns absolute path
- **Cloud**: Creates temp file, uploads to S3, returns URL

### `file_exist(workspace: str, filename: str) -> bool`

- **Local**: Uses `os.path.isfile()`
- **Cloud**: Uses S3 `head_object()` with error handling

## Review-Grade Rules / Contracts

1. **LocalStorage must not depend on cloud attributes**. It should not reference `endpoint` or `bucket_name`.
2. **Return type differences are intentional**:
   - Local returns filesystem paths
   - Cloud returns URLs
     Callers must treat these as opaque strings and not assume local path semantics.
3. **Workspace normalization**: implementations should consistently handle trailing `/` in `workspace`.
4. **One URL format**: never build or parse bucket URLs by hand. Use `CloudStorage.object_url()` and
   `CloudStorage.key_from_url()`, so stored URLs stay readable whatever the provider.
5. **Cloud temp file cleanup**: failures should not leave `proc/` artifacts behind.

## Gotchas (current code reality)

1. **Inconsistent docstrings**: LocalStorage docstring incorrectly says "cloud storage".
2. **LocalStorage.\_get_absolute_filename is incorrect**: references undefined `self.endpoint` and `self.bucket_name`. Any call to this method will fail.
3. **Cloud workspace ignores episode_id**: always returns `transcripts/` regardless of parameter.
4. **CloudStorage.file_exist() error semantics**: non-404 errors should not be treated as “file exists”. Reviews should ensure correct boolean behavior.

## Usage Example

```python
from src.storage import LocalStorage, CloudStorage

# Local development
storage = LocalStorage()
workspace = storage.create_episode_workspace(1)  # "data/transcripts/episode_001/"
path = storage.save_file(workspace, "transcript.txt", "content")

# Production (cloud)
storage = CloudStorage()
workspace = storage.create_episode_workspace(1)  # "transcripts/"
url = storage.save_file(workspace, "transcript.txt", "content")
```
