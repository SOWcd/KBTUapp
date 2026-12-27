# Changes from the original kbtu_qa.csv (190 rows, 186 kept)

The assistant's documents read this file (`kbtu/docs.py`, source "kbtu-qa (salyamq, MIT)", academic year 2025-26: its
answers name 2025-26, so a newer handbook wins where they disagree).

Every row: Markdown links and escapes turned into plain text; the `original_answer` column left out (the unedited
answer, `answer` is its cleaned version).

Dropped:
- 85: "nothing happens without a B1 certificate in 25-26": scoped to a year that has ended.
- 121: "KBTU has no Presidential scholarship": a negative claim nothing here can confirm (the scholarship is a national one).
- 180: the clubs' Instagram list: the app's Clubs tab is the live list; a static copy goes stale.
- 186: "a room's first digit is its floor, the second its building": the app takes a room's floor only from the map
  (guessing from digits gave wrong answers), and the row's own example ("65: floor 0, building 6") contradicts it.

Fixed:
- 2, 5, 132: the schedule link wsp.kbtu.kz/StudentSchedule -> uninet.kbtu.kz/student/schedule (the portal page the
  app's schedule import reads and links).
- 43: the "you can skip these courses, nobody is punished" aside cut: advice, not a fact.
- 104: the question asked about the increased scholarship, the answer is the regular one's (row 65 has the increased);
  the question now asks about the scholarship.
- 106, 122: a staff member's own mailbox removed (personal data); the offices' mailboxes stay.
- 28, 74, 76, 79, 82, 128: the exam session is called by the students' own Russian word, as everywhere in the app.
