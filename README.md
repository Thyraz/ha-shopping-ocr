# Shopping OCR

Shopping OCR lets you scan your handwritten shopping lists and import them to [Bring!](https://www.home-assistant.io/integrations/bring/) through Home Assistant.

It is a Home Assistant integration with an enclosed dashboard card.

<p align="center">
  <img src="docs/images/shopping-ocr-card.png" width="500" alt="Shopping OCR dashboard card with a Bring! list selector, Take photo and Gallery buttons">
</p>

## Setup

You need Home Assistant 2026.11.0 or later, Bring! and an
[AI Task](https://www.home-assistant.io/integrations/ai_task/) that can read photos.

I tested *Shopping OCR* with OpenAI’s **GPT-6 Luna**. It reads my handwriting
and matches items to existing Bring! entries very reliably. If you run into
problems, try a different model for your AI task.

[![Open Shopping OCR in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Thyraz&repository=ha-shopping-ocr&category=integration)

1. Use the button above to add the repository, install Shopping OCR and restart Home Assistant.
2. Under **Settings → Devices & services**, add **Shopping OCR** and choose your AI task.
3. Add the **Shopping OCR** card to your dashboard and select a Bring! list.

[Manual installation](dist/README.md)

## Privacy

The card removes the photo’s original metadata, including any GPS coordinates,
before uploading it for the AI task.

By default, your AI provider receives the photo and your current and recent
Bring! items. You can turn off **Send Bring! items to the AI task** in the
integration settings, *Shopping OCR* only sends the photo. But then it adds
items without checking what’s already on the list, so you may get duplicates.

## Customize recognition

In the Shopping OCR integration settings, choose **Edit recognition prompt**
and add explanations or examples for your own list format, such as “When I write ‘PB’, use ‘Peanut butter’.”
The prompt applies to all cards. Choose **Restore default prompt** to reset it.

![Review before import. The handwritten list appears next to the suggested items, with PB recognized as Peanut butter and the crossed-out tea left unchecked.](docs/images/shopping-ocr-review.png)
