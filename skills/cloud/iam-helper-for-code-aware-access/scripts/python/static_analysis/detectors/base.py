"""Base class for scanner detectors."""

import abc

from scan_results_proto import scan_results_pb2

from . import call_site


class Detector(abc.ABC):
  """Finds one kind of scanner result among the calls in a single file.

  The scanner creates one instance per file and offers each call to the
  detectors in order. The first detector to claim a call wins.
  """

  # Import roots that make a file relevant to this detector.
  imports: tuple[str, ...] = ()
  # Whether to offer calls to classes defined in the scanned file.
  local_classes: bool = False

  def __init__(self, file: call_site.FileContext):
    self.file = file

  @abc.abstractmethod
  def collect(
      self, site: call_site.CallSite, results: scan_results_pb2.ScanResults
  ) -> bool:
    """Appends any finding for `site` to `results`, returns True if claimed."""
