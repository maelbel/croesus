"""Reading files people upload to import (bank statements, broker positions): the upload itself,
the OFX tokenizer and CSV primitives. Each module turns what is read here into its own rows.

Everything here treats the file as untrusted input and raises ImportFileError with a message meant
for the user.
"""
