# HackProp UI (frontend/)

React 18 + TypeScript (strict) + Vite. Lives next to `app/` but is served **by the FastAPI app**:
`npm run build` writes into `../app/static/`, which `app/main.py` serves at `/` (+ `/assets`).
The browser only talks to `/ui/*` on our server; it never sees an account token.

```sh
cd frontend
npm ci                 # Node 20.19+ (Vite 8)
npm run dev            # http://127.0.0.1:5173, proxies /ui -> http://127.0.0.1:8080 (run the app + ../kit/service.py)
npm test               # vitest: PaymentSplitCard, SourceChips/SourceDrawer, API client
npm run build          # tsc -b (strict) + vite build -> ../app/static
```

| Path | Role |
|---|---|
| `src/types.ts` | typed contract, mirrors the pydantic models in `app/ui_api.py` |
| `src/api/client.ts` | typed fetch wrappers + `ApiError(kind)` for `/ui/message`, `/ui/report`, `/ui/fixtures`, `/ui/lang` |
| `src/i18n/` | UI strings; Azerbaijani only; other languages can be added with the same keys |
| `src/components/PaymentSplitCard.tsx` | the offer: pack, days, price, mobile/wallet split bar, confirm/decline; after the turn it shows what the **account** says happened (new receipt → "Aktivləşdirildi", otherwise "ödəniş edilmədi", account unreadable → neutral) |
| `src/components/SourceChips.tsx`, `SourceDrawer.tsx` | KB codes under each answer; click → title, full text, page |
| `src/components/AccountPanel.tsx` | tariff, line/roaming badges, balances (highlight on change), packs with usage bar + auto-renew, last receipt, service report |

The card buttons only send chat messages ("Bəli, təsdiq edirəm" / "Xeyr, istəmirəm"); the engine decides.
Below 860 px the account panel becomes a drawer (close button + backdrop).

The built files in `app/static/` are committed so the Python app shows the UI without Node; rebuild after any change here.
