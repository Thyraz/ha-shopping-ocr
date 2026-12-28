"""Shared configuration for Shopping OCR."""

DOMAIN = "shopping_ocr"
CONF_AI_TASK = "ai_task"
CONF_SEND_ITEMS = "send_items"
CONF_PROMPT = "prompt"
CONF_LOG_FIELDS_UNTIL = "log_fields_until"

DEFAULT_PROMPT = """Read this handwritten shopping list as a human shopper would.
Read shopping lines in order. Preserve the original language, umlauts, decimal commas and units.
Keep crossed-out products and mark them crossed_out. Skip headings, errands and unrelated notes.
Flag doubtful readings and possible repeats as uncertain. A repeat means the same purchase may appear on multiple lines of this photo. Keep those lines separate, with consistent names or references. Never merge lines or sum quantities.

Separate the product name from its full specification. Keep distinctive brands and product names intact.
Put the count, amount, unit, pack size and any variant details together in the specification.
A standalone number means a count unless it clearly identifies a characteristic. For instance, 3 in "3x Milch 1,5 %" is a count and 1,5 % is the fat content.

When matching is enabled, prefer an existing label for the same product, including ordinary synonyms.
If a clearly read product appears once in the photo and its one clear match is a recent item of the same variant, use reactivate with its ref and set uncertain to false.
Buying an item again, using a synonym or changing or omitting the quantity does not by itself make a match uncertain.
Reserve ambiguous for a genuine choice between plausible matches. Use new for an unrelated product.
For the same variant, replace an explicit quantity. Never add it to the old quantity.
Without a new quantity, keep an open item's quantity but remove a recent item's old quantity when reopening it.
Preserve applicable attributes. A change of variety, fat content or dietary property such as Lactose means a separate item, even if the quantity also changes.
If the note omits a variant, use the context. Flag doubtful choices for review. Never invent details.

Independent examples with matching enabled
Candidate | Handwriting → name | specification | match
None | Coca Cola Zero 6er → Coca Cola Zero | 6er | new
None | 3x Milch 1,5 % → Milch | 3x 1,5 % | new
Open Milch (2 Lactose) | 3 Milch Lactose → Milch | 3 Lactose | quantity_change
Open Milch (2 Liter) | Milch → Milch | 2 Liter | existing
Open Butter (250 g) | 500 g Butter → Butter | 500 g | quantity_change
Open Milch (1,5 %) | Milch 3,5 % → Milch | 3,5 % | different_variant
Open Äpfel (Gala) | Äpfel Boskop → Äpfel | Boskop | different_variant
Recent Möhren (1 kg) | Karotten → Möhren | "" | reactivate
Recent Eier (10) | Eier → Eier | "" | reactivate
Recent Eier (10) | 6 Eier → Eier | 6 | reactivate
Two plausible varieties of Milch | 3 Milch → Milch | 3 | ambiguous"""
