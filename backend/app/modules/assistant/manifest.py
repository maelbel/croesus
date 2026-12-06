from app.platform.apps import AppManifest

MANIFESTS = [
    AppManifest(
        id="assistant",
        name="Assistant",
        icon="i-lucide-sparkles",
        route="/assistant",
        order=70,
        provides=("assistant",),
        uses=("transactions", "payees", "envelopes", "accounts", "liabilities"),
        # Opt-in: until the user turns it on, nothing it does runs and nothing leaves the server.
        default_enabled=False,
    ),
]
