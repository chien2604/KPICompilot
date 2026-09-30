import logging


def configure_logging() -> None:
    """Thiết lập cấu hình cần thiết cho hoạt động tương ứng."""

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
