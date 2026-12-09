"""Optional explicit candidate input; canonical Gold behavior remains the default."""
from pathlib import Path
from src.load.storage import create_client
from src.orchestration.candidate_source import from_record


def source_client(config, record=None, expected_sha256=None):
    if (record is None) != (expected_sha256 is None):
        raise ValueError('Candidate source record and checksum must be supplied together')
    client = create_client(config, max_attempts=1)
    try:
        if record is None:
            return client
        path = Path(record)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError('Invalid candidate source record file')
        return from_record(client, config.bucket, path.read_bytes(), expected_sha256)
    except BaseException:
        client.close()
        raise
