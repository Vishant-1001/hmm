# Everyone Housed

Bed limit calculator, building map, a planner that schedules works and moves together, and an AI assistant that talks with each resident.

- `backend/capacity.py`: the bed limit rules, with sources
- `backend/building.py`: the invented demo building and layout options
- `backend/planner.py`: the planner, and a separate checker that replays every night
- `backend/cases.py`: approval, delays, refusals, lost beds, unsafe rooms and saved plans
- `backend/agent.py`: the AI assistant and its three tools
- `backend/compare.py`: compares the planner with simpler methods
- `backend/demo_case.py`: invented residents, beds and work times
- `backend/main.py`: the API
- `web/`: the building map, the owner's plan, the resident's page and the engineer file

## Run

    cd backend
    python -m pip install -r requirements.txt
    python -m uvicorn main:app --port 8000

In a second terminal:

    cd web
    npm install
    npm run dev

Open http://localhost:3000. Run the tests with `python -m pytest` inside `backend`.

Plans are saved in `backend/data`. Delete that folder to start fresh.

## AI assistant

It uses Claude Opus 5.6 and needs a Claude Console account. Everything else works without it. Sign in before starting the backend:

    ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart

## Demo on phones

Run `npm run build` and `npm run start` in `web`. On the same Wi-Fi, open `http://<this computer's address>:3000`.
There are no accounts: anyone who can open the site can make a plan, and anyone with a plan's link can act as its owner. Use invented data only.

## Comparison, 40 invented buildings

Late works, refusals and lost beds were the same for every method. Averages per building, from `backend/comparison.json`:

| Method | Buildings within the limit | Nights without a bed | Finish day |
|---|---|---|---|
| Planner with replanning | 37 of 40 | 0.6 | 45 |
| Planner, one plan only | 16 of 40 | 8.9 | 42 |
| Two-week waves | 11 of 40 | 28.9 | 48 |
| Clear everyone out | 21 of 40 | 1,221.7 | 46 |

The surprises are invented, so this shows how the methods compare, not what will happen in Dubai. It does not test the AI assistant.
