Why venv? I used virtual environment to make the environment separate from the global one, and for this project i will use that venv. it has its own Python and its own installed libraries, so two projects can use different pandas versions without clashing, and deleting it can't break your system Python.

Why raw data stays out of git? Because following the standards we do not share the raw data, cause it might not be open to public and some are licensed so we are not allowed to share it. raw data is big and can be downloaded again, and git is for code, not data.

