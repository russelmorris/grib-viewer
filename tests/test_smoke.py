from pathlib import Path


def test_import_package() -> None:
    import weather4d
    assert weather4d.__version__ == "0.1.0"


def test_seed_polar_present(seeds_dir: Path) -> None:
    assert (seeds_dir / "outremer 55.w4d").is_file()
