# Logs

Cashlume writes one file a day here, such as `2026-12-14.log`, with one line for every step it takes. Files older than 30 days are deleted.

    2026-12-14 09:41:07 | page | POST /expenses/add | add expense | 302 | 14 ms | person 1
    2026-12-14 09:41:20 | assistant | Chose who answers: budget | task 12 | person 1

To watch it live: `tail -f logs/$(date +%F).log`

- **page**: a page or form, its result and how long it took
- **account**: sign-ins and security changes
- **assistant**: each step of an answer, the records it looked up and every approval
- **autopilot**: scheduled jobs
- **email**: whether an email was sent
- **error**: what failed, and where in the code

People appear only as a number. Names, emails, amounts, notes, questions, passwords and codes are never written here.

The log files stay out of Git. If `DATA_DIR` is set, they go in its `logs` folder. `LOG_DIR` chooses another place.
