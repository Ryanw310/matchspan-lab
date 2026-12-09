# CricketIQ
A Python-first cricket analytics app in development for the Big Bash League. CricketIQ starts with historical player stats, with plans for match predictions and SuperCoach squad planning.

Run locally (Windows)

Open Command Prompt in the CricketIQ project folder, where app.py is located.

First-time setup

python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

Add the sample match

Download the Big Bash League JSON ZIP from Cricsheet. Extract 524920.json into data\sample\ so the app can load it. Create the folder if needed. Match data is provided by Cricsheet under the Open Data Commons Attribution License.

Start the app

.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1

Open the Local URL shown in the terminal. Choose PM Nevill to check that the app displays 3 batting runs. Press Ctrl+C in the terminal to stop the app.

## Run the tests

After completing the first-time setup above, open Command Prompt in the project folder and run:

```cmd
.venv\Scripts\python.exe -m pip install pytest
.venv\Scripts\python.exe -m pytest -q
```

The current suite should report `3 passed`. The tests use fictional match data, so you can run them without downloading the Cricsheet archive or starting Streamlit.
