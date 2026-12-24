// Сторінка нотаток: та сама, що у web_01_frontend, але запити робить згенерований клієнт (src/client).
// Браузер TypeScript не читає: `npm run build` перевіряє типи і складає все в ../dist/assets/app.js.
import { createNote, getNote, listNotes, login, updateNote } from "./client";
import { client } from "./client/client.gen";

const TOKEN = "notes_token";                       // під цим ім'ям токен лежить у sessionStorage вкладки
const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

// Клієнт сам додає Authorization: Bearer … туди, де цього вимагає контракт
client.setConfig({ auth: () => sessionStorage.getItem(TOKEN) ?? undefined });

// Дані з відповіді, а помилку перетворити на текст для людини
async function take<T>(request: Promise<{ data?: T; error?: unknown; response?: Response }>): Promise<T> {
  const { data, error, response } = await request;
  if (response?.status === 401) sessionStorage.removeItem(TOKEN);       // токен застарів — знову форма входу
  if (data !== undefined) return data;
  if (error instanceof Error) throw error;                              // сервер не відповів
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  throw new Error(typeof detail === "string" ? detail : "Перевір, що ти ввів");
}

function show(id: string): void {
  for (const section of document.querySelectorAll("section")) section.hidden = section.id !== id;
}

async function showList(): Promise<void> {
  const notes = await take(listNotes());
  $("notes").replaceChildren(...notes.map((note) => {
    const done = document.createElement("input");
    done.type = "checkbox";
    done.checked = note.done;
    done.ariaLabel = `Виконано: ${note.title}`;
    done.onchange = () => act(() => take(updateNote({ path: { note_id: note.id }, body: { done: done.checked } })));

    const link = document.createElement("a");
    link.href = `/my/${note.id}`;
    link.textContent = note.title;                 // textContent, а не innerHTML: назва — це текст, а не розмітка

    const item = document.createElement("li");
    item.append(done, " ", link);
    return item;
  }));
  show("list");
}

async function showNote(id: number): Promise<void> {
  const note = await take(getNote({ path: { note_id: id } }));
  $("title").textContent = note.title;
  $("text").textContent = note.content;
  show("note");
}

// Що показати, вирішує адреса: / — список, /my/4 — нотатка 4
async function render(): Promise<void> {
  const note = location.pathname.match(/^\/my\/(\d+)$/);
  $("notes").replaceChildren();                    // після виходу на сторінці не лишається чужих назв
  if (!sessionStorage.getItem(TOKEN)) show("login");
  else if (location.pathname === "/") await showList();
  else if (note) await showNote(Number(note[1]));
  else show("missing");
}

// Виконати дію, перемалювати сторінку, помилку показати словами
async function act(action: () => Promise<unknown>): Promise<void> {
  const text = (error: unknown) => (error instanceof Error ? error.message : String(error));
  let problem = "";
  try { await action(); } catch (error) { problem = text(error); }
  try { await render(); } catch (error) { problem = text(error); if (!sessionStorage.getItem(TOKEN)) show("login"); }
  $("message").textContent = problem;
}

$<HTMLFormElement>("login-form").onsubmit = (event) => {
  event.preventDefault();
  const form = new FormData($<HTMLFormElement>("login-form"));
  const body = { username: String(form.get("username")), password: String(form.get("password")) };
  act(async () => sessionStorage.setItem(TOKEN, (await take(login({ body }))).access_token));
};

$<HTMLFormElement>("add-form").onsubmit = (event) => {
  event.preventDefault();
  const form = $<HTMLFormElement>("add-form");
  act(async () => {
    await take(createNote({ body: { title: String(new FormData(form).get("title")) } }));
    form.reset();
  });
};

$("logout").onclick = () => act(async () => sessionStorage.removeItem(TOKEN));

act(async () => {});                               // перший показ
