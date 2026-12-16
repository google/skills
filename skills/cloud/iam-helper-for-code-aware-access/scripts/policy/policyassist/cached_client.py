"""Cached client for etag-versioned PolicyAssist list methods."""

from typing import ClassVar
from absl import logging

from policyassist import cache
from policyassist import client
import pydantic
from pydantic import alias_generators
import requests


class _ListPage(pydantic.BaseModel):
  """One page of an etag-versioned list method; items are parsed separately."""

  model_config = pydantic.ConfigDict(
      validate_by_name=True,
      alias_generator=alias_generators.to_camel,
      extra="allow",
  )

  next_page_token: str | None = None
  etag: str | None = None


class CachedPolicyAssistClient[T: pydantic.BaseModel](
    client.PolicyAssistClient
):
  """Fetches all items of an etag-versioned list method, cached by etag.

  Subclasses set the list method and how its items are parsed:

    class PermissionsMappingClient(
        CachedPolicyAssistClient[PermissionsMapping]
    ):
      METHOD = "fetchClientMethodPermissions"
      ITEMS_KEY = "methodMappings"
      ITEM_TYPE = PermissionsMapping

  The cached etag is sent with the first request. If the server returns the
  same etag and no items, the cached items are used. Otherwise all pages are
  fetched and cached under the new etag.
  """

  METHOD: ClassVar[str]
  ITEMS_KEY: ClassVar[str]
  ITEM_TYPE: ClassVar[type[pydantic.BaseModel]]

  def __init__(
      self,
      cloud_project_id: str,
      items_cache: cache.Cache,
      policyassist_url: str = client.DEFAULT_URL,
      session: requests.Session | None = None,
  ):
    """Initializes the client.

    Args:
      cloud_project_id: The project to bill API requests to.
      items_cache: The cache for persisting fetched items.
      policyassist_url: PolicyAssist API base url (ending in version path).
      session: The HTTP session for API requests. Defaults to a session
        authorized with Application Default Credentials.
    """
    super().__init__(cloud_project_id, policyassist_url, session)
    self._cache = items_cache
    self._items_adapter = pydantic.TypeAdapter(list[self.ITEM_TYPE])

  def _fetch_items(self) -> list[T]:
    """Returns all items, using the cache if its etag is current.

    Raises:
      client.PolicyAssistError: If unable to return the items.
    """
    cache_etag = self._cache.get_current_key()
    try:
      page = self._fetch_page(etag=cache_etag)
    except client.PolicyAssistError as e:
      if not cache_etag or e.status_code != 404:
        raise
      self._cache.evict(key=cache_etag)
      cache_etag = None
      page = self._fetch_page()
    etag = page.etag

    if cache_etag and etag == cache_etag and not self._page_items(page):
      cached = self._read_cache(cache_etag)
      if cached is not None:
        return cached
      self._cache.evict(key=cache_etag)
      page = self._fetch_page()  # Refetch all items, bad cache.
      etag = page.etag

    items = self._page_items(page)
    while page.next_page_token:
      page = self._fetch_page(page_token=page.next_page_token, etag=etag)
      if page.etag != etag:
        raise client.PolicyAssistError(
            "Version changed during multi-page response (try again)."
        )
      items.extend(self._page_items(page))

    if etag:
      try:
        self._write_cache(items, etag)
      except cache.CacheWriteError as e:
        logging.exception("Failed to write cache: %s", e)
    return items

  def _fetch_page(
      self, page_token: str | None = None, etag: str | None = None
  ) -> _ListPage:
    """Fetches one page of the list method."""
    params = {}
    if page_token:
      params["pageToken"] = page_token
    if etag:
      params["etag"] = etag
    return self._get(f":{self.METHOD}", _ListPage, params=params)

  def _page_items(self, page: _ListPage) -> list[T]:
    """Parses the items of a page."""
    raw = (page.model_extra or {}).get(self.ITEMS_KEY) or []
    try:
      return self._items_adapter.validate_python(raw)
    except pydantic.ValidationError as e:
      raise client.PolicyAssistError(
          f"Unexpected PolicyAssist response: {e}"
      ) from e

  def _write_cache(self, items: list[T], etag: str) -> None:
    """Caches the items under the given etag."""
    data = self._items_adapter.dump_json(items, by_alias=True, indent=2)
    self._cache.write(key=etag, data=data.decode("utf-8"))

  def _read_cache(self, etag: str) -> list[T] | None:
    """Returns the cached items, or None if missing or malformed."""
    try:
      return self._items_adapter.validate_json(self._cache.fetch(key=etag))
    except (
        cache.CacheMissError,
        cache.CacheCorruptionError,
        pydantic.ValidationError,
    ):
      return None
