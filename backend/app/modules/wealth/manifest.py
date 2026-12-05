from app.platform.apps import AppManifest

MANIFESTS = [
    AppManifest(
        id="accounts",
        name="Accounts",
        icon="i-lucide-wallet",
        route="/accounts",
        order=10,
        provides=("accounts", "valuations", "assets", "net_worth"),
        can_hide=False,
    ),
    AppManifest(
        id="liabilities",
        name="Liabilities",
        icon="i-lucide-landmark",
        route="/liabilities",
        order=20,
        provides=("liabilities",),
    ),
]
