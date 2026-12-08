from app.platform.apps import AppManifest

MANIFESTS = [
    AppManifest(
        id="insights",
        name="Insights",
        icon="i-lucide-chart-line",
        route="/insights",
        order=35,
        provides=("insights",),
        uses=("accounts", "transactions", "liabilities"),
    ),
]
