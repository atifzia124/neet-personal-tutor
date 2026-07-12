"""End-to-end smoke test against the real app via httpx ASGI transport.

Exercises the full student journey plus admin generation, using the seeded
SQLite database. Run: python -m scripts.smoke_test
"""

from __future__ import annotations

import asyncio

import httpx

from app.main import create_app

P = "/api/v1"


async def main() -> None:
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    # ASGITransport does not drive lifespan events, so start the DI container
    # (which builds the DB engine + AI provider) via the app's lifespan context.
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as c:
        # health
        assert (await c.get("/health")).json()["status"] == "ok"

        # register a student
        import uuid
        email = f"aditi_{uuid.uuid4().hex[:8]}@test.com"
        r = await c.post(f"{P}/auth/register/student", json={
            "email": email, "password": "Password123", "full_name": "Aditi Sharma",
            "grade": 12,
        })
        assert r.status_code == 201, r.text
        tok = r.json()
        h = {"Authorization": f"Bearer {tok['access_token']}"}

        me = (await c.get(f"{P}/auth/me", headers=h)).json()
        assert me["role"] == "student"
        print("✓ registered + /me:", me["email"], "onboarded=", me["onboarding_completed"])

        # onboarding
        r = await c.put(f"{P}/students/me/onboarding", headers=h, json={
            "target_score": 660, "exam_date": "2027-05-03",
            "daily_hours_target": 6, "preferred_study_time": "evening",
        })
        assert r.status_code == 200, r.text
        print("✓ onboarding done, days_to_exam=", r.json()["days_to_exam"])

        # browse syllabus — Biology-only for the beta (scope guard)
        subjects = (await c.get(f"{P}/content/subjects", headers=h)).json()
        assert len(subjects) >= 1
        assert all(s["name"] == "biology" for s in subjects), subjects
        print("✓ subjects (biology-only):", [s["name"] for s in subjects])

        # start adaptive practice + answer several questions
        s = (await c.post(f"{P}/practice/sessions", headers=h, json={"mode": "adaptive"})).json()
        assert s["question"], "no question served"
        sid = s["id"]
        q = s["question"]
        answered = 0
        correct = 0
        for _ in range(8):
            # pick correct option by peeking is impossible (client doesn't know);
            # answer the first option to simulate a student.
            pick = q["options"][0]["id"]
            r = await c.post(f"{P}/practice/sessions/{sid}/attempts", headers=h, json={
                "question_id": q["id"], "selected_option_id": pick, "time_taken_seconds": 40,
            })
            assert r.status_code == 200, r.text
            ev = r.json()
            answered += 1
            correct += 1 if ev["is_correct"] else 0
            assert ev["feedback"]
            if not ev["next_question"]:
                break
            q = ev["next_question"]
        summ = (await c.post(f"{P}/practice/sessions/{sid}/complete", headers=h)).json()
        print(f"✓ practice: answered={answered} correct={correct} accuracy={summ['accuracy']}")

        # mastery read model updated
        mastery = (await c.get(f"{P}/students/me/mastery", headers=h)).json()
        assert len(mastery) >= 1
        print("✓ mastery rows:", len(mastery))

        # tutor
        conv = (await c.post(f"{P}/tutor/conversations", headers=h, json={})).json()
        msgs = (await c.post(f"{P}/tutor/conversations/{conv['id']}/messages", headers=h, json={
            "content": "Explain the cell theory and who proposed it",
        })).json()
        assert len(msgs) == 2 and msgs[1]["role"] == "tutor"
        assert msgs[1]["citations"], "tutor answer must be grounded/cited"
        print("✓ tutor replied with", len(msgs[1]["citations"]), "citation(s)")

        # feedback loop: thumbs + report on the tutor answer
        tutor_msg_id = msgs[1]["id"]
        fb = await c.post(f"{P}/feedback", headers=h, json={
            "target_type": "tutor_message", "target_id": tutor_msg_id, "rating": "up",
        })
        assert fb.status_code == 201, fb.text
        rep = await c.post(f"{P}/feedback", headers=h, json={
            "target_type": "tutor_message", "target_id": tutor_msg_id,
            "rating": "report", "reason": "unclear",
        })
        assert rep.status_code == 201, rep.text
        assert rep.json()["context_snapshot"]["prompt_ref"], "feedback should snapshot prompt version"
        print("✓ feedback submitted (thumbs + report with prompt-version snapshot)")

        # revision due (should exist after practice)
        due = (await c.get(f"{P}/revision/due?include_upcoming=true", headers=h)).json()
        print("✓ revision scheduled concepts:", len(due))
        if due:
            r = await c.post(f"{P}/revision/{due[0]['schedule_id']}/review", headers=h, json={"quality": 4})
            assert r.status_code == 200
            print("  ✓ reviewed one, next at", r.json()["next_revision_at"])

        # planner
        plan = (await c.get(f"{P}/planner/today", headers=h)).json()
        assert plan["items"], "plan should have items"
        print("✓ study plan items:", len(plan["items"]))
        if plan["items"]:
            await c.post(f"{P}/planner/items/{plan['items'][0]['id']}/complete", headers=h)

        # mock test
        mocks = (await c.get(f"{P}/mocks", headers=h)).json()
        assert mocks, "no mocks seeded"
        att = (await c.post(f"{P}/mocks/{mocks[0]['id']}/start", headers=h)).json()
        res = (await c.post(f"{P}/mock-attempts/{att['id']}/submit", headers=h, json={
            "answers": [
                {"question_id": qq["id"], "selected_option_id": qq["options"][0]["id"]}
                for qq in att["questions"]
            ],
        })).json()
        print(f"✓ mock submitted: score={res['score']}/{res['max_score']} correct={res['correct']}")

        # error notebook: mock produced wrong answers -> mistakes listed
        nb = (await c.get(f"{P}/notebook/summary", headers=h)).json()
        mistakes = (await c.get(f"{P}/notebook/mistakes", headers=h)).json()
        assert nb["mistakes"] == len(mistakes), (nb, len(mistakes))
        print(f"✓ error notebook: {nb['mistakes']} mistake(s) collected")
        if mistakes:
            m0 = mistakes[0]
            # bookmark it, list, then re-attempt correctly -> it clears
            b = (await c.put(f"{P}/bookmarks/{m0['question_id']}", headers=h)).json()
            assert b["bookmarked"] is True
            bl = (await c.get(f"{P}/bookmarks", headers=h)).json()
            assert any(x["question_id"] == m0["question_id"] for x in bl)
            r = (await c.post(f"{P}/notebook/reattempt", headers=h, json={
                "question_id": m0["question_id"],
                "selected_option_id": m0["correct_option_id"],
                "time_taken_seconds": 45,
            })).json()
            assert r["is_correct"] and r["cleared"], r
            after = (await c.get(f"{P}/notebook/mistakes", headers=h)).json()
            assert all(x["question_id"] != m0["question_id"] for x in after)
            # toggle bookmark off again
            b2 = (await c.put(f"{P}/bookmarks/{m0['question_id']}", headers=h)).json()
            assert b2["bookmarked"] is False
            print("✓ notebook re-attempt clears mistake; bookmark toggle round-trips")

        # weekly report + daily goal
        wk = (await c.get(f"{P}/analytics/weekly", headers=h)).json()
        assert len(wk["days"]) == 7
        assert wk["totals"]["questions"] > 0
        assert wk["daily_goal"]["target_questions"] >= 10
        print(f"✓ weekly report: {wk['totals']['questions']} Qs this week, "
              f"goal {wk['daily_goal']['done_today']}/{wk['daily_goal']['target_questions']} today")

        # Reader (Books): library → full-text content → highlight/note → progress → search
        books = (await c.get(f"{P}/books", headers=h)).json()
        assert books and books[0]["chapters"], "no readable books"
        bch = books[0]["chapters"][0]["id"]
        rc = (await c.get(f"{P}/books/chapters/{bch}/content", headers=h)).json()
        assert len(rc["blocks"]) > 30 and any(b["type"] == "heading" for b in rc["blocks"]), rc
        print(f"✓ reader: '{rc['chapter']['title']}' — {len(rc['blocks'])} blocks (full chapter)")
        para = next(b for b in rc["blocks"] if b["type"] == "paragraph")
        hl = await c.post(f"{P}/books/chapters/{bch}/annotations", headers=h, json={
            "kind": "highlight", "color": "yellow", "start_block_id": para["id"],
            "start_offset": 0, "end_block_id": para["id"], "end_offset": 18, "quote": para["text"][:18]})
        note = (await c.post(f"{P}/books/chapters/{bch}/annotations", headers=h, json={
            "kind": "note", "start_block_id": para["id"], "note_text": "revise", "quote": para["text"][:15]})).json()
        assert hl.status_code == 201
        anns = (await c.get(f"{P}/books/chapters/{bch}/annotations", headers=h)).json()
        assert {a["kind"] for a in anns} == {"highlight", "note"}
        await c.put(f"{P}/books/chapters/{bch}/progress", headers=h, json={"block_index": 8, "percent": 20.0})
        again = (await c.get(f"{P}/books/chapters/{bch}/content", headers=h)).json()
        assert again["progress"]["percent"] == 20.0
        hits = (await c.get(f"{P}/books/chapters/{bch}/search", headers=h, params={"q": "DNA"})).json()
        assert len(hits) > 0
        await c.delete(f"{P}/books/annotations/{note['id']}", headers=h)
        after = (await c.get(f"{P}/books/chapters/{bch}/annotations", headers=h)).json()
        assert len(after) == 1
        print(f"✓ reader annotations + progress + search ({len(hits)} hits); note delete works")

        # analytics dashboard + prediction
        dash = (await c.get(f"{P}/analytics/dashboard", headers=h)).json()
        pred = dash["prediction"]
        ceiling = pred["max_score"]
        assert ceiling == 360, pred  # biology-only beta
        assert 0 <= pred["confidence_low"] <= pred["predicted_score"] <= pred["confidence_high"] <= ceiling
        print(f"✓ dashboard: predicted={pred['predicted_score']} "
              f"band={pred['confidence_low']}-{pred['confidence_high']} "
              f"weak={len(dash['weak_concepts'])}")

        # notifications (plan_ready should have been created)
        notes = (await c.get(f"{P}/notifications", headers=h)).json()
        print("✓ notifications:", len(notes))

        # freemium cap sanity: upgrade to plus
        up = (await c.post(f"{P}/auth/upgrade", headers=h, json={"tier": "plus"})).json()
        assert up["tier"] == "plus"
        print("✓ upgraded to", up["tier"])

        # ---- admin flow ----
        radmin = await c.post(f"{P}/auth/login", json={
            "email": "admin@aarambh.app", "password": "Admin1234",
        })
        ah = {"Authorization": f"Bearer {radmin.json()['access_token']}"}
        stats = (await c.get(f"{P}/admin/stats", headers=ah)).json()
        print("✓ admin stats:", stats)
        # generate an AI question (goes to pending_review)
        concept_id = mastery[0]["concept_id"]
        gen = await c.post(f"{P}/admin/questions/generate", headers=ah, json={
            "concept_id": concept_id, "difficulty": "medium", "count": 1,
        })
        assert gen.status_code == 201, gen.text
        qid = gen.json()[0]["id"]
        queue = (await c.get(f"{P}/admin/questions?status=pending_review", headers=ah)).json()
        assert any(x["id"] == qid for x in queue)
        assert (await c.post(f"{P}/admin/questions/{qid}/approve", headers=ah)).status_code == 204
        print("✓ admin generated + approved 1 AI question (human QA gate works)")

        # admin sees the feedback queue and triages a report
        fb_stats = (await c.get(f"{P}/admin/feedback/stats", headers=ah)).json()
        assert fb_stats["reports"] >= 1 and fb_stats["thumbs_up"] >= 1
        fb_queue = (await c.get(f"{P}/admin/feedback?status=open", headers=ah)).json()
        assert fb_queue, "admin should see open feedback"
        resolved = await c.post(
            f"{P}/admin/feedback/{fb_queue[0]['id']}/resolve?status=reviewed", headers=ah
        )
        assert resolved.status_code == 200
        print(f"✓ admin feedback queue: {fb_stats['reports']} report(s), triaged 1")

        # ---- parent flow ----
        pemail = f"verma_{uuid.uuid4().hex[:8]}@test.com"
        rp = await c.post(f"{P}/auth/register/parent", json={
            "email": pemail, "password": "Password123", "full_name": "Mr Verma",
            "student_email": email,
        })
        assert rp.status_code == 201, rp.text
        ph = {"Authorization": f"Bearer {rp.json()['access_token']}"}
        kids = (await c.get(f"{P}/parent/children", headers=ph)).json()
        assert len(kids) == 1
        summ = (await c.get(f"{P}/parent/children/{kids[0]['student_id']}/summary", headers=ph)).json()
        print(f"✓ parent sees child: {summ['full_name']} on_track={summ['on_track']} "
              f"predicted={summ['predicted_score']}")

    print("\nALL SMOKE TESTS PASSED ✅")


if __name__ == "__main__":
    asyncio.run(main())
