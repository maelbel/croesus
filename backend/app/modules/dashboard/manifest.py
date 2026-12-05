from app.platform.apps import AppManifest

MANIFESTS = [
    AppManifest(
        id="dashboard",
        name="Dashboard",
        icon="i-lucide-layout-dashboard",
        route="/",
        order=0,
        provides=("dashboard_layout",),
        uses=("accounts", "liabilities", "envelopes"),
        can_hide=False,
    ),
]
