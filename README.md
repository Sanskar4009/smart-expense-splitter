# Smart Expense Splitter & Cash Flow Minimizer (Flask + SQLite + Docker)

Premium fintech-style web app for splitting expenses and minimizing settlement transactions using a **graph + greedy** algorithm.

## Features

- Signup/Login with Flask sessions
- Add/remove members with instant avatar generation
- Add expenses:
  - Equal split
  - Custom split (validated to match total)
- Cash Flow Optimizer:
  - Netting of active debts into per-member balances
  - Greedy settlement to reduce the number of transfers
- Analytics Dashboard:
  - Pie chart (spend by category)
  - Monthly trends (last 6 months)
  - Spending insights (top spender/receiver)
- Transaction history:
  - Search + filter
  - Export to PDF
- Settings:
  - Light/Dark theme
  - Notifications preference

## Technologies

- Backend: Python Flask
- Database: SQLite
- Frontend: HTML5, CSS3, JavaScript
- Charts: Chart.js
- UI: Glassmorphism styling + Font Awesome icons
- PDF Export: ReportLab
- DevOps: Docker + Docker Compose

## Architecture

User
↓
Frontend (HTML/CSS/JS)
↓
Flask Backend
↓
SQLite Database
↓
Docker Container

### System Architecture (Mermaid)

```mermaid
flowchart TD
  U[User] --> F[Web UI]
  F --> B[Flask Backend]
  B --> D[(SQLite)]
  B --> G[Cash Flow Optimizer (graph + greedy)]
```

## Data Flow Diagrams (DFD)

### DFD Level 0

```mermaid
flowchart LR
  U[User] --> UI[Web Pages]
  UI --> APP[Flask App]
  APP --> DB[(SQLite)]
  APP --> OPT[Algorithm Module]
```

### DFD Level 1 (Cash Flow Optimizer)

```mermaid
flowchart TD
  OPT1[Read active debt transactions] --> OPT2[Compute net balances]
  OPT2 --> OPT3[Greedy match biggest debtor/creditor]
  OPT3 --> OPT4[Mark debts settled]
  OPT4 --> OPT5[Insert optimized transfers]
  OPT5 --> UI2[Return optimized result]
```

## Use Case Diagram

```mermaid
flowchart TB
  A[User] --> UC1[Add Members]
  A --> UC2[Add Expenses]
  A --> UC3[Run Optimization]
  A --> UC4[View Analytics]
  A --> UC5[Export Transactions PDF]
  A --> UC6[Update Settings]
```

## Flowchart (Optimization)

```mermaid
flowchart TD
  S[Collect active debts] --> N[Net balances per member]
  N --> D{Has debtors and creditors?}
  D -->|Yes| G[Greedy match: min(owed, receivable)]
  G --> U[Update remaining balances]
  U --> D
  D -->|No| R[Return minimized transfers]
```

## Database Schema

SQLite tables created:

- `users`
- `members`
- `expenses`
- `transactions`

High-level columns:

- `users`: `email`, `password_hash`, `display_name`, `theme_preference`, `notifications_enabled`
- `members`: `user_id`, `name`
- `expenses`: `user_id`, `title`, `category`, `total_amount`, `payer_member_id`, `split_type`, `shares_json`, `notes`
- `transactions`: `user_id`, `from_member_id`, `to_member_id`, `amount`, `expense_id`, `tx_type`, `is_active`, timestamps

## Algorithm Explanation (Graph + Greedy)

### Representation (Graph)

Each active debt is a directed edge:

- `from_member_id -> to_member_id` with weight = `amount`

When we net balances:

- If `i owes j A`, then:
  - `balance[i] -= A`
  - `balance[j] += A`

### Greedy Minimization

1. Split members into:
   - **Debtors**: negative balance
   - **Creditors**: positive balance
2. Sort:
   - biggest debtor first (most negative)
   - biggest creditor first (most positive)
3. While both lists are non-empty:
   - transfer = min(debtor_remaining, creditor_remaining)
   - update both remaining values

### Complexity

- Time: **O(n_debts + n_members log n_members)**
  - netting is linear in edges
  - sorting dominates
  - greedy loop is linear after sorting
- Space: **O(n_members)**

Code location:

- `algorithm.py`

## Installation

### Local (without Docker)

```bash
cd project
python -m venv .venv
.venv\\Scripts\\activate   # Windows
pip install -r requirements.txt
python app.py
```

Then open: `http://localhost:5000`

## Docker Setup

Run:

```bash
cd project
docker-compose up --build
```

Then open: `http://localhost:5000`

## Screenshots

Placeholders (add your app screenshots here during presentation):

- Splash Screen
- Login / Signup
- Dashboard
- Add Expense
- Members
- Transaction History (Search/Filter + PDF Export)
- Analytics (Pie + Trend)
- Optimization (Debt Graph + Minimized Transfers)
- Profile & Settings (Theme Toggle)

## Future Scope

- Support selecting custom participants per expense
- Add real-time group sync (websocket)
- Multi-currency support
- Stronger PDF templates and branded invoices
- Optional “automatic optimization” after each expense
- More advanced optimization criteria (minimize payments subject to constraints)

