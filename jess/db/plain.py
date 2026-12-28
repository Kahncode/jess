"""What a model or a server wrote, as PostgreSQL can keep it."""


def plain[T](value: T) -> T:
    """It may write what isn't text, a NUL, or half of a surrogate pair."""
    if isinstance(value, str):
        return value.replace("\0", "").encode("utf-8", "replace").decode()  # pyright: ignore[reportReturnType]
    if isinstance(value, dict):
        return {plain(key): plain(each) for key, each in value.items()}  # pyright: ignore[reportReturnType]
    return [plain(each) for each in value] if isinstance(value, list) else value  # pyright: ignore[reportReturnType]
