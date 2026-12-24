"""When each zone's partition last changed, for its item's `updated`."""


def zone_updated(previous: dict, checksum: str, synced: str) -> str:
    """Keep the previous time for a byte-identical partition, else this build's."""
    if previous.get("file_checksum") == checksum and previous.get("updated"):
        return previous["updated"]
    return synced
