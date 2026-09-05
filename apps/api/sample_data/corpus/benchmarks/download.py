"""Download the public benchmark inputs the corpus adapts, pinned by SHA-256.

    cd apps/api && uv run python -m sample_data.corpus.benchmarks.download

Files land under `sample_data/corpus/benchmarks/data/` (git-ignored). Nothing is committed:
the Cordeau instances publish no licence text, and the Manhattan benchmark zip is 760 MB of
which only a few text members are needed (fetched individually by HTTP range request, see
`real_demand.manhattan`). A checksum mismatch is an error, never a warning, so every test that
consumes these files runs against exactly the bytes recorded here.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"

_CORDEAU_BASE = "http://neumann.hec.ca/chairedistributique/data/darp/"

CORDEAU_MANIFEST: dict[str, tuple[str, str]] = {
    # name: (relative url, sha256) -- a representative selection, not the whole set.
    "a2-16": (
        "branch-and-cut/a2-16",
        "8392678f35b9981149bdc21b98000e7cd2fd7d5fdc1874dc85a6a821b813bbef",
    ),
    "a2-20": (
        "branch-and-cut/a2-20",
        "a8c620b52945e37a4e6b43e0bf2f370bda51952fee9f6ab65974ae1626105e6c",
    ),
    "a2-24": (
        "branch-and-cut/a2-24",
        "860a44a530701aa6a4d2791d4a39c4fd975ec6805450cc4deb33b8d13151ac6f",
    ),
    "a3-24": (
        "branch-and-cut/a3-24",
        "5fada9d873f10a8d00e29ae41275378f1e333b5c59871c44b2cb6a54ecd674d6",
    ),
    "a3-36": (
        "branch-and-cut/a3-36",
        "ca1b9d39ef85e84cc7102d02db31fd56d77c0ae4f50398edcbc99e6ee143fb0e",
    ),
    "a4-32": (
        "branch-and-cut/a4-32",
        "e1404356dd5e437f5b6b4964a9a58afe433a49ad592931e82932e3c881413896",
    ),
    "a4-48": (
        "branch-and-cut/a4-48",
        "86c2938dd8494ae8c011dea52b15b45262e4ae7b0986c210dd506653755c6759",
    ),
    "a5-50": (
        "branch-and-cut/a5-50",
        "6735577ab7440669b794d6e26ddf10b11f0795145e0da092bc5cb38ac308fc75",
    ),
    "a6-60": (
        "branch-and-cut/a6-60",
        "331c8172f23ff493899febd1d4ca13207b78412c9d93e1b0e75014f53cd137ed",
    ),
    "a8-96": (
        "branch-and-cut/a8-96",
        "5cd140e5ed9df9bd657a0ad5b37f5b96dc6922fa7192ac74948cbae20e03522c",
    ),
    "b2-16": (
        "branch-and-cut/b2-16",
        "858a23b19251e539730df18027d644ab873809433b85b765d335bb509b9a045f",
    ),
    "b3-30": (
        "branch-and-cut/b3-30",
        "39be38c90779b12a6c440d36fbe9d36d3b81dac00540e83f2674efe8aa5a28e5",
    ),
    "b4-40": (
        "branch-and-cut/b4-40",
        "65546f54ab78b2f0eea2b544142c4a0849ad15f2b28efa558178058eb34b282a",
    ),
    "b5-50": (
        "branch-and-cut/b5-50",
        "9435dfbc1bb7c289978006a4146631ddc926ed864c82be3ae2d15d308443ee28",
    ),
    "pr01": ("tabu/pr01", "1f7df7dae49f72bb19f8e14a8b1edc990032a1c4ea3b85eed5399b7af0276022"),
    "pr02": ("tabu/pr02", "287d9ec28b9f7399ae2d78b9373bdbbb34daf3b77da38b0407806428353cc64e"),
    "pr03": ("tabu/pr03", "d0b314caa9c11c165bfe5117468b226971cbf62f76921940b43403946b537766"),
    "pr05": ("tabu/pr05", "acee47f20b2099924d3541265166a4678665111feefa198ab570bbba7542d122"),
    "pr07": ("tabu/pr07", "2fe278bf70bb17766434fc98411273f0da527f418c4227447a11bbaf0761a2c9"),
    "pr09": ("tabu/pr09", "a2a7c1e681a33306f0615e4d521c5422c90e5ff5b0f055385df8afcc7c7bfb46"),
    "pr11": ("tabu/pr11", "6556ea17b1d7135ab676d566b7cec62aff901753400dc67c30d73ce3c1927641"),
}


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(url: str, destination: Path, expected_sha256: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and sha256_of(destination) == expected_sha256:
        return
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 -- fixed http host
        data = response.read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_sha256:
        raise RuntimeError(
            f"{url}: checksum mismatch (expected {expected_sha256}, got {actual}); refusing to use"
        )
    destination.write_bytes(data)


def download_cordeau(data_dir: Path = DATA_DIR) -> list[Path]:
    paths: list[Path] = []
    for name, (relative, digest) in CORDEAU_MANIFEST.items():
        destination = data_dir / "cordeau" / name
        fetch(_CORDEAU_BASE + relative, destination, digest)
        paths.append(destination)
    return paths


def main(argv: list[str]) -> int:
    which = set(argv[1:]) or {"cordeau", "manhattan"}
    if "cordeau" in which:
        for path in download_cordeau():
            print(f"ok {path.relative_to(DATA_DIR)}")
    if "manhattan" in which:
        from ..real_demand.manhattan import download_manhattan

        for path in download_manhattan():
            print(f"ok {path.relative_to(DATA_DIR)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
