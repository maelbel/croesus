from app.platform.apps import AppManifest

MANIFESTS = [
    AppManifest(
        id="envelopes",
        name="Envelopes",
        icon="i-lucide-mail",
        route="/envelopes",
        order=30,
        provides=("envelopes",),
    ),
]
