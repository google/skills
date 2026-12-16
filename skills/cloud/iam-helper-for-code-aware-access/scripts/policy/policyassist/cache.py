"""Generic filesystem cache for use saving persisted data.

The cache writes a file to the system's cache directory, in the following
format:

<base_dir>/<system>/<key>/<filename>

The cache supports a fixed size, and will evict the least recently modified
entry if the size limit is reached. Fetching of the most recently modified
entry is supported, as well as explicit eviction of a specific key or all
keys.
"""

import os
import shutil
import platformdirs


class CacheOperationError(Exception):
  """Base exception for all cache-related errors."""


class CacheMissError(CacheOperationError):
  """Raised when a requested cache key is not found."""


class CacheWriteError(CacheOperationError):
  """Raised when writing to the cache fails."""


class CacheCorruptionError(CacheOperationError):
  """Raised when reading cache files fails or data is corrupted."""


def get_default_base_dir() -> str:
  """Returns the default base cache directory."""
  env_dir = os.environ.get("IAM_CODE_TO_POLICY_CACHE_DIR")
  if env_dir:
    return env_dir
  return platformdirs.user_cache_dir(
      appname="iam_code_aware_access_skill",
      appauthor="Google",
  )


class Cache:
  """Generic key-based filesystem cache for a named subsystem.

  Structure on disk:
    <base_dir>/<system>/<key>/<filename>
  """

  def __init__(
      self,
      system: str,
      base_dir: str | None = None,
      filename: str = "mapping.json",
      cache_size: int = 1,
  ) -> None:
    """Initializes the filesystem Cache.

    Args:
      system: Subdirectory name representing the subsystem namespace.
      base_dir: Optional root cache directory (defaults to OS user cache).
      filename: Name of the cache file stored inside each key's directory.
      cache_size: Maximum number of keys to store per instance. LRM eviction is
        used if the cache exceeds this size (number of directories). 0 means no
        limit.
    """
    if not system:
      raise ValueError("Cache system name must be a non-empty string.")
    self._cache_size = cache_size
    self._system = system
    self._base_dir = (
        os.path.expanduser(base_dir) if base_dir else get_default_base_dir()
    )
    self._system_dir = os.path.join(self._base_dir, self._system)
    self._filename = filename

  def get_current_key(self) -> str | None:
    """Returns the most recently modified key in the cache, or None."""
    if not os.path.isdir(self._system_dir):
      return None

    candidates = []
    try:
      entries = [e.name for e in os.scandir(self._system_dir) if e.is_dir()]
    except OSError:
      return None

    for entry in entries:
      entry_path = os.path.join(self._system_dir, entry)
      cache_file = os.path.join(entry_path, self._filename)
      if os.path.isdir(entry_path) and os.path.isfile(cache_file):
        try:
          mtime = os.path.getmtime(entry_path)
          candidates.append((mtime, entry))
        except OSError:
          continue

    if not candidates:
      return None

    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]

  def has(self, key: str) -> bool:
    """Checks whether the cache contains data for the specified key."""
    if not key:
      return False
    cache_file = os.path.join(self._system_dir, key, self._filename)
    return os.path.isfile(cache_file)

  def fetch(self, key: str) -> str:
    """Fetches raw unparsed data for the key.

    Args:
      key: The cache key (e.g. ETag) to fetch.

    Returns:
      Raw string content stored in the cache file.

    Raises:
      CacheMissError: If the key is not found in the cache.
      CacheCorruptionError: If the cache file cannot be read.
    """
    if not key:
      raise CacheMissError("Cache key cannot be empty.")

    cache_file = os.path.join(self._system_dir, key, self._filename)
    if not os.path.isfile(cache_file):
      raise CacheMissError(
          f"Cache miss for system '{self._system}': key '{key}' not found."
      )

    try:
      with open(cache_file, "r", encoding="utf-8") as f:
        return f.read()
    except OSError as e:
      self.evict(key)  # Evict possibly corrupt cache entry.
      raise CacheCorruptionError(
          f"Failed to read cache file at {cache_file}: {e}"
      ) from e

  def write(self, key: str, data: str) -> None:
    """Writes raw data to the cache under key, evicting older keys.

    Args:
      key: The cache key (e.g. etag) to write under.
      data: Raw string data to write.

    Raises:
      ValueError: If key is empty.
      CacheWriteError: If writing to the cache fails.
    """
    if not key:
      raise ValueError("Cache key must be a non-empty string.")

    key_dir = os.path.join(self._system_dir, key)
    cache_file = os.path.join(key_dir, self._filename)
    temp_file = f"{cache_file}.tmp.{os.getpid()}"

    try:
      os.makedirs(key_dir, exist_ok=True)
      with open(temp_file, "w", encoding="utf-8") as f:
        f.write(data)
      os.replace(temp_file, cache_file)
    except OSError as e:
      if os.path.exists(temp_file):
        try:
          os.remove(temp_file)
        except OSError:
          pass
      raise CacheWriteError(
          f"Failed to write cache for system '{self._system}', key '{key}': {e}"
      ) from e

    # Maybe evict older keys if cache size is exceeded.
    self.maybe_size_evict()

  def evict(self, key: str | None = None) -> None:
    """Evicts a specific key or all keys under this system if key is None."""
    if not os.path.isdir(self._system_dir):
      return

    if key is not None:
      key_dir = os.path.join(self._system_dir, key)
      if os.path.isdir(key_dir):
        shutil.rmtree(key_dir, ignore_errors=True)
    else:
      try:
        entries = [e.name for e in os.scandir(self._system_dir) if e.is_dir()]
      except OSError:
        return None
      for entry in entries:
        entry_path = os.path.join(self._system_dir, entry)
        if os.path.isdir(entry_path):
          shutil.rmtree(entry_path, ignore_errors=True)

  def maybe_size_evict(self):
    """Evict entries from the cache if needed."""
    if self._cache_size <= 0:
      return

    try:
      entries = [e.name for e in os.scandir(self._system_dir) if e.is_dir()]
    except OSError:
      return None

    if len(entries) > self._cache_size:
      entries.sort(
          key=lambda x: os.path.getmtime(os.path.join(self._system_dir, x)),
          reverse=True,
      )
      for entry in entries[self._cache_size:]:
        entry_path = os.path.join(self._system_dir, entry)
        shutil.rmtree(entry_path, ignore_errors=True)
