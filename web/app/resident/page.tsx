"use client";

import { useEffect, useRef, useState } from "react";
import { getJson, post } from "../api";
import { type Lang, WORDS } from "./words";

type Offer = { day: number; kind: "leave" | "temporary" | "return" | "other_flat" | "room"; to: string; until: number | null; rent: number; minutes: number };
type Mine = {
  id: string; start_date: string; today: number; place: string; rent: number; minutes: number; answered: boolean; waiting_for_person: boolean;
  moves: Offer[]; chat: { who: "user" | "assistant"; text: string }[];
};

export default function ResidentPage() {
  const [me, setMe] = useState<Mine | null>(null);
  const [lang, setLang] = useState<Lang>("en");
  const [text, setText] = useState("");
  const [sent, setSent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const working = useRef(false);
  const end = useRef<HTMLDivElement>(null);
  const url = () => `/api/resident/${encodeURIComponent(new URLSearchParams(location.search).get("link") ?? "none")}`;

  useEffect(() => {
    const load = () => getJson<Mine>(url()).then((m) => { if (!working.current) setMe(m); });
    load().catch((e) => setError(e.message));
    const t = setInterval(() => load().catch(() => {}), 3000);
    return () => clearInterval(t);
  }, []);
  const lines = me?.chat.length ?? 0;
  useEffect(() => { if (lines || sent) end.current?.scrollIntoView({ block: "nearest" }); }, [lines, sent]);

  const t = WORDS[lang];
  if (!me) return <main className="loading">{error || "Loading…"}</main>;

  const act = async (path: string, body: object) => {
    working.current = true;
    setBusy(true);
    setError("");
    try {
      setMe(await post<Mine>(`${url()}/${path}`, body));
      return true;
    } catch (e) {
      setError((e as Error).message);
      await getJson<Mine>(url()).then(setMe).catch(() => {});
      return false;
    } finally {
      working.current = false;
      setBusy(false);
    }
  };
  const answer = (a: string) => act("answer", { answer: a, moves: me.moves });
  const send = async () => {
    const message = text.trim();
    if (!message) return;
    setSent(message);
    setText("");
    if (!(await act("chat", { text: message }))) setText(message);
    setSent("");
  };

  const date = (day: number) => {
    const d = new Date(`${me.start_date}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + day);
    return d.toLocaleDateString({ en: "en-GB", hi: "hi-IN", ar: "ar-AE" }[lang], { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
  };
  const place = (p: string) => p.replace(/^flat /, `${t.flat} `);
  const compare = (n: number, old: number) => (n === old ? "" : ` (${t.nowIs} ${old})`);

  return (
    <div lang={lang} dir={lang === "ar" ? "rtl" : "ltr"} className="phone">
      <header>
        <p className="brand">{me.id}</p>
        <div className="langs" role="group" aria-label="Language">
          {(["en", "hi", "ar"] as const).map((l) => <button key={l} lang={l} aria-pressed={lang === l} onClick={() => setLang(l)}>{{ en: "English", hi: "हिन्दी", ar: "العربية" }[l]}</button>)}
        </div>
      </header>
      <main>
        <h1>{t.hello}</h1>
        {me.place === "no bed" ? <p className="alert">{t.noBed}</p> : <p className="sub">{t.now} {place(me.place)}</p>}

        {me.moves.length === 0 ? me.place !== "no bed" && <p className="card">{t.wait}</p> : (
          <section className="card">
            {me.moves.map((m) => (
              <div className="offer" key={`${m.day}${m.kind}`}>
                <h2>{t[m.kind].replace("{to}", place(m.to))}</h2>
                <p>{t.on.replace("{day}", date(m.day))}{m.until !== null && <>, {t.until.replace("{day}", date(m.until))}</>}</p>
                {(m.kind === "leave" || m.kind === "temporary") && (
                  <dl>
                    <div><dt>{t.rent}</dt><dd>AED {m.rent}{compare(m.rent, me.rent)}</dd></div>
                    <div><dt>{t.trip}</dt><dd>{m.minutes} {t.min}{compare(m.minutes, me.minutes)}</dd></div>
                  </dl>
                )}
              </div>
            ))}
            {me.answered ? <p className="said-yes">{t.thanks}</p> : (
              <>
                <p><b>{t.ask}</b> {t.free}</p>
                <div className="choices">
                  <button className="primary" disabled={busy} onClick={() => answer("yes")}>{t.yes}</button>
                  <button disabled={busy} onClick={() => answer("not_this")}>{t.notThis}</button>
                  <button disabled={busy} onClick={() => answer("no_move")}>{t.noMove}</button>
                </div>
              </>
            )}
          </section>
        )}
        {me.waiting_for_person && <p className="status">{t.person}</p>}

        <section className="card">
          <h2>{t.chat}</h2>
          <p className="sub-small">{t.chatHint}</p>
          <div className="chat" aria-live="polite">
            {me.chat.map((m, i) => <p key={i} dir="auto" className={m.who === "user" ? "mine" : "theirs"}>{m.text}</p>)}
            {sent && <><p dir="auto" className="mine">{sent}</p><p className="theirs">{t.thinking}</p></>}
            <div ref={end} />
          </div>
          {error && <p className="alert" role="alert">{error}</p>}
          <form onSubmit={(e) => { e.preventDefault(); send(); }}>
            <input dir="auto" aria-label={t.write} placeholder={t.write} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
            <button className="primary" disabled={busy || !text.trim()}>{t.send}</button>
          </form>
        </section>
      </main>
    </div>
  );
}
