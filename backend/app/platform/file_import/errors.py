class ImportFileError(ValueError):
    """An uploaded file (OFX, QFX or CSV) can't be imported. The message is shown to the user as-is."""
