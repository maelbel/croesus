from app.platform.apps import AppManifest

MANIFESTS = [
    AppManifest(
        id="pulse",
        name="Pulse",
        icon="i-lucide-activity",
        route="/",
        order=0,
        uses=("accounts", "transactions", "recurring", "envelopes"),
        can_hide=False,
    ),
]
