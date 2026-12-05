import threading
from unittest import mock

from app import config, inbox, pipeline
from app.phone import Phone
from tests.helpers import TempDataTestCase, letter


class FakeAudio:
    """受話器と本体スピーカーの偽物。hang_on に含まれる文を読むところで受話器を置いたことにする。"""

    def __init__(self, hang_on=None):
        self.log = []
        self.hang_on = hang_on
        self.recording = threading.Event()
        self.spoke = threading.Event()

    def say_handset(self, text, stop):
        self.log.append(("handset", text))
        if self.hang_on and self.hang_on in text:
            stop.set()
            return False
        return not stop.is_set()

    def beep_handset(self, stop=None):
        self.log.append(("beep",))
        return True

    def record(self, path, stop, limit, warn_at=None, on_warn=None, placed_at=None):
        self.log.append(("record",))
        path.write_bytes(b"RIFF")
        self.recording.set()
        stop.wait(5)
        return "hangup"

    def say_speaker(self, text):
        self.log.append(("speaker", text))
        self.spoke.set()

    def chime_speaker(self):
        self.log.append(("chime",))


class PhoneTest(TempDataTestCase):
    def make(self, audio, status="sent"):
        self.sent = []
        self.played = []

        def send(wav):
            self.sent.append(wav)
            return pipeline.Result(status)

        return Phone(audio, send=send, on_played=self.played.append)

    def talk(self, phone, audio):
        phone.lift()
        self.assertTrue(audio.recording.wait(2), "録音が始まらない")
        phone.hang_up()
        phone.wait_idle(2)

    def test_no_letters_then_send(self):
        audio = FakeAudio()
        phone = self.make(audio)
        self.talk(phone, audio)
        self.assertEqual(audio.log, [("beep",), ("record",), ("speaker", "送りました")])
        self.assertEqual(len(self.sent), 1)

    def test_queued_message(self):
        audio = FakeAudio()
        phone = self.make(audio, status="queued")
        self.talk(phone, audio)
        self.assertIn(("speaker", "送れませんでした。あとでもう一度送ります"), audio.log)

    def test_empty_recording_says_nothing(self):
        audio = FakeAudio()
        phone = self.make(audio, status="empty")
        self.talk(phone, audio)
        self.assertFalse([e for e in audio.log if e[0] == "speaker"])

    def test_plays_letters_in_order_then_records(self):
        letter(self.conn, "元気にしてる？", sender="たつや")
        letter(self.conn, "週末に行くね", sender="ゆうた")
        audio = FakeAudio()
        phone = self.make(audio)
        self.talk(phone, audio)
        said = [e[1] for e in audio.log if e[0] == "handset"]
        self.assertEqual(said, [
            "お便りが2件あります。",
            "1件目です。たつやさんから、お便りです。元気にしてる？",
            "2件目です。ゆうたさんから、お便りです。週末に行くね",
            "お返事があれば、ピーのあとにどうぞ",  # 12/5：返事ができると伝えてから「ピー」
        ])
        self.assertEqual(inbox.unplayed(self.conn), [])
        self.assertEqual([p["sender_name"] for p in self.played], ["たつや", "ゆうた"])
        self.assertEqual(audio.log[-3:], [("beep",), ("record",), ("speaker", "送りました")])

    def test_hang_up_during_second_letter(self):
        letter(self.conn, "元気にしてる？", sender="たつや")
        letter(self.conn, "週末に行くね", sender="ゆうた")
        audio = FakeAudio(hang_on="週末")
        phone = self.make(audio)
        phone.lift()
        phone.wait_idle(2)
        left = inbox.unplayed(self.conn)
        self.assertEqual([r["sender_name"] for r in left], ["ゆうた"])  # 途中のものは未再生のまま
        self.assertNotIn(("record",), audio.log)  # 録音しない
        self.assertEqual(self.sent, [])

    def test_hang_up_during_reply_prompt(self):
        """「お返事があれば」の途中で置いたら、「ピー」も録音もしない。お便りは聞いたことにする。"""
        letter(self.conn, "元気にしてる？", sender="たつや")
        audio = FakeAudio(hang_on="お返事があれば")
        phone = self.make(audio)
        phone.lift()
        phone.wait_idle(2)
        self.assertEqual(inbox.unplayed(self.conn), [])
        self.assertNotIn(("beep",), audio.log)
        self.assertNotIn(("record",), audio.log)
        self.assertFalse([e for e in audio.log if e[0] == "speaker"])  # 「受話器の調子が…」と言わない

    def test_send_crash_does_not_promise_retry(self):
        audio = FakeAudio()
        phone = Phone(audio, send=mock.Mock(side_effect=RuntimeError("whisper")))
        self.talk(phone, audio)
        spoken = [e[1] for e in audio.log if e[0] == "speaker"]
        self.assertEqual(len(spoken), 1)
        self.assertNotIn("あとでもう一度送ります", spoken[0])

    def test_lift_again_while_sending(self):
        """送り係が文字起こし中でも、次の受話器はすぐ使える。"""
        audio = FakeAudio()
        release = threading.Event()

        def slow_send(wav):
            release.wait(5)
            return pipeline.Result("sent")

        phone = Phone(audio, send=slow_send)
        phone.lift()
        audio.recording.wait(2)
        phone.hang_up()
        phone._session.join(2)
        audio.recording.clear()
        phone.lift()
        self.assertTrue(audio.recording.wait(2), "文字起こし中に次の録音が始まらない")
        phone.hang_up()
        release.set()
        phone.wait_idle(2)
        self.assertEqual(audio.log.count(("record",)), 2)


class LimitTest(TempDataTestCase):
    def test_beep_at_limit(self):
        audio = FakeAudio()
        audio.record = lambda path, stop, limit, warn_at=None, on_warn=None, placed_at=None: (path.write_bytes(b""), "limit")[1]
        phone = Phone(audio, send=lambda wav: pipeline.Result("sent"))
        with mock.patch.object(config, "RECORD_LIMIT_SECONDS", 1):
            phone.lift()
            phone._session.join(2)
            phone.wait_idle(2)
        self.assertEqual([e for e in audio.log if e == ("beep",)], [("beep",), ("beep",)])


class HandsetTroubleTest(TempDataTestCase):
    """USB 音声アダプターが抜けているときなど（11/8 朝、実機で起きた）。"""

    def test_record_error_is_not_sent(self):
        audio = FakeAudio()
        audio.record = lambda path, stop, limit, warn_at=None, on_warn=None, placed_at=None: "error"
        sent = []
        phone = Phone(audio, send=sent.append)
        phone.lift()
        phone.wait_idle(2)
        self.assertEqual(sent, [])
        self.assertIn(("speaker", "受話器の調子がよくないようです。いったん置いて、もう一度取ってください"), audio.log)

    def test_nothing_left_after_cut_is_not_sent(self):
        """受話器を置いたあとの音を切ったら何も残らなかった：送らず、何も言わない（12/5）。"""
        audio = FakeAudio()
        seen = []

        def record(path, stop, limit, warn_at=None, on_warn=None, placed_at=None):
            seen.append(placed_at())
            path.write_bytes(b"RIFF")
            return "empty"

        audio.record = record
        sent = []
        phone = Phone(audio, send=sent.append)
        phone.lift()
        phone.wait_idle(2)
        self.assertEqual(sent, [])
        self.assertEqual(seen, [None])  # 取った直後は「置いた瞬間」がない
        self.assertNotIn("speaker", [e[0] for e in audio.log])

    def test_playback_failure_keeps_letter_unplayed(self):
        letter(self.conn, "元気？", sender="たつや")
        audio = FakeAudio()
        audio.say_handset = lambda text, stop: False  # 置いていないのに流せなかった
        played = []
        phone = Phone(audio, send=lambda wav: None, on_played=played.append)
        phone.lift()
        phone.wait_idle(2)
        self.assertEqual(len(inbox.unplayed(self.conn)), 1)  # 「聞いた」にしない
        self.assertEqual(played, [])
        self.assertEqual([e[0] for e in audio.log], ["speaker"])

    def test_beep_failure_does_not_record(self):
        audio = FakeAudio()
        audio.beep_handset = lambda stop=None: False
        phone = Phone(audio, send=lambda wav: None)
        phone.lift()
        phone.wait_idle(2)
        self.assertNotIn(("record",), audio.log)
        self.assertEqual([e[0] for e in audio.log], ["speaker"])


class SentDisplayTest(TempDataTestCase):
    """送ったあと、「送りました」と話した言葉をモニターに出す（11/20 変更。LINE に送った要約は出さない）。"""

    def run_with(self, result):
        from app.display import State
        audio = FakeAudio()
        state = State()
        phone = Phone(audio, send=lambda wav: result, display_state=state)
        phone.lift()
        audio.recording.wait(2)
        phone.hang_up()
        phone.wait_idle(2)
        return state.snapshot()

    def test_sent_shows_what_was_said(self):
        from app import stt
        said = stt.Transcript(text="膝が痛いけん、病院の予約をしてほしいんよ", duration=5, speech_seconds=4,
                              unclear=False, elapsed=1)
        _, notice, sent = self.run_with(pipeline.Result("sent", said, summary="膝が痛いそうです"))
        self.assertEqual(sent, "膝が痛いけん、病院の予約をしてほしいんよ")
        self.assertIsNone(notice)

    def test_sent_without_transcript_shows_title_only(self):
        _, _, sent = self.run_with(pipeline.Result("sent"))
        self.assertIs(sent, True)  # 「送りました」だけ

    def test_queued_shows_notice_only(self):
        _, notice, sent = self.run_with(pipeline.Result("queued"))
        self.assertIsNone(sent)
        self.assertEqual(notice, "送れませんでした。あとでもう一度送ります")
