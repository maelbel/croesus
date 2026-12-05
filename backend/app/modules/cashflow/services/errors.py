class ImportFileError(ValueError):
    """A bank file (OFX, QFX or CSV) can't be imported. The message is shown to the user as-is."""
