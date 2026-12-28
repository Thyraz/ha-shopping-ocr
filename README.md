# Shopping OCR

Take a photo of your handwritten shopping list or choose one from your gallery.
Shopping OCR reads it in Home Assistant. Check the items and quantities, then
tap **Import** to update your [Bring!](https://www.home-assistant.io/integrations/bring/) list.

## Setup

You’ll need Home Assistant 2026.12 or later, Bring! and an
[AI Task](https://www.home-assistant.io/integrations/ai_task/) that can read photos.

[![Open Shopping OCR in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Thyraz&repository=ha-Shopping-ocr&category=integration)

1. Use the button above to add the repository, install Shopping OCR and restart Home Assistant.
2. Under **Settings → Devices & services**, add **Shopping OCR** and choose your AI task.
3. Add the **Shopping OCR** card to your dashboard and select a Bring! list.

[Manual installation](dist/README.md)

By default, your AI provider receives the photo and your current and recent
Bring! items. If you turn off **Send Bring! items to the AI task** in the
integration settings, Shopping OCR stops sharing your list. It then adds
items without checking what’s already on the list, so you may get duplicates.
