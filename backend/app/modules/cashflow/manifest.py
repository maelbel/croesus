from app.platform.apps import AppManifest

MANIFESTS = [
    AppManifest(
        id="cashflow",
        name="Cash flow",
        icon="i-lucide-arrow-left-right",
        route="/cashflow",
        order=15,
        provides=("transactions", "imports", "payees", "recurring"),
        uses=("accounts",),
    ),
]
