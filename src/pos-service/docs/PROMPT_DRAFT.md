# Add menu and stock by describing them (prompt -> draft -> review -> save)

* `POST /api/v1/menu/ai-draft {prompt}` (`menu.manage`, feature `ai`) and `POST /api/v1/inventory/ai-draft {prompt}` (`inventory.manage`).
* The model only DRAFTS. Nothing is saved by these calls. The owner sees the draft (prices editable, rows removable) and presses Save;
  the web app then uses the normal endpoints (`/menu/categories`, `/menu/items`, `/inventory/items/bulk`), so every existing rule applies.
* Everything the model returns is cleaned and bounded: names, 0..100000 prices, variant extras, g / ml / pcs units (kg and litre are
  converted), at most 80 rows, duplicates and rows without a name dropped, items already in stock skipped. The prompt text is treated as data.
* Needs an AI provider on the server (GEMINI_API_KEY + GEMINI_MODEL, or AI_TEXT_PROVIDER=xai); without one the owner gets the plain
  "AI is not set up" message (503), like Suggest recipe.
* UI: Manage > Menu "Add with a prompt", Manage > Inventory "Add with a prompt" (`PromptAddSheet.tsx`).
