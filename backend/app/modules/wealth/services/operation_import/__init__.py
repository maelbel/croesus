"""An investment account's operations ledger, imported from the broker's history export (OFX or
CSV): the file is read into an OperationStatement (statement.py, ofx.py, csv.py), each row
classified new, duplicate or rejected (importer.py's plan_operations), shown for review, then
saved, with a 30-day undo. See issue #188 for the rules.
"""
