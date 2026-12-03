# POS numeric quick-codes + favourites

Lets a cashier/waiter add a dish on the POS screen by typing a number on a keyboard, instead of clicking/tapping —
and lets the owner bump fast-sellers or personal favourites to the front, so they land on the shortest codes.

## How the code is decided

There is no stored "code" column. A dish's code is simply **its position** in `GET /menu/items`'s own order:

1. Favourited items first (`MenuItem.is_favorite`, newest manage-menu toggle).
2. Then everything else, alphabetically by name.

The code is fixed-width, zero-padded: 2 digits for up to 99 items, 3 for 100-999, etc
(`web-business-admin/src/app/pos/_components/MenuPanel.tsx` `codeWidth`). A menu that goes from 80 to 120 items
widens from 2 to 3 digits automatically and every code shifts — codes are not meant to be memorised across a menu
change, only within a shift.

**Why fixed-width, not variable-length with Enter**: typing is uniform and instant — press exactly `codeWidth`
digits and the dish is added the moment the last one lands, no Enter key, no waiting to see if another digit is
coming. The cost is that a small menu "wastes" a leading zero (dish #3 is "03"), which is a fair trade for a
restaurant's usual 20-150 item menu.

## Backend

- `MenuItem.is_favorite: bool` (default false).
- `GET /menu/items` orders `is_favorite DESC, name ASC` — this order **is** the code order; nothing else assigns or
  stores codes.
- `POST /menu/items` / `PUT /menu/items/{id}` / `PATCH /menu/items/{id}` all accept `is_favorite` (omitted =
  unchanged on update, false on create).
- No automatic "top sellers" promotion is built — the owner marks favourites by hand (star checkbox in Manage > Menu
  > edit item), informed by whatever they already know or by Reports > Top Items.

## Frontend (web-business-admin POS, `MenuPanel.tsx`)

- Codes are computed from the full `items` prop (the server's order), **not** from `pool` (veg-filtered) or `shown`
  (category tab / search filtered) — so a code always names the same dish no matter what is currently on screen.
  Typing a code works even while a different category tab or a search is active.
- A small badge (top-left corner of each card) shows the code.
- The search box also takes the code: typing `7` or `07` shows dish 07 first, then the dishes whose code starts with those digits
  (`searchByCode` in `src/lib/dishSearch.ts`). Words still use the name search.
- Digit keys accumulate in a buffer (ignored while typing in the search box or another text field, while the order
  is locked/billed, or while a modifier-choice sheet is open). The buffer clears itself after ~1.2s of inactivity if
  it never reaches full width, so a stray single digit can't silently complete a later, unrelated keypress.
- A small floating indicator (bottom-right of the menu panel) shows the digits typed so far (e.g. "0_") while the
  buffer is partially filled.
- Not built: the waiter-app mobile menu screen (touch-first, no keyboard) and any announcement of the code to screen
  readers (the badge is `aria-hidden`; this is a sighted power-user shortcut, not an accessibility feature).
