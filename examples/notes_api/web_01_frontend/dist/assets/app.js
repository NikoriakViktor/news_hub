// Сторінка нотаток: вхід, список, одна нотатка. Без фреймворку і без збирання: браузер виконує цей файл як є.
const TOKEN = "notes_token";                       // під цим ім'ям токен лежить у sessionStorage вкладки
const $ = (id) => document.getElementById(id);

// Один запит до API: додати токен, прочитати JSON, помилку перетворити на текст для людини
async function call(path, options = {}) {
  const token = sessionStorage.getItem(TOKEN);
  const headers = { ...options.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  const data = await response.json();
  if (response.status === 401) sessionStorage.removeItem(TOKEN);        // токен застарів — знову форма входу
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Перевір, що ти ввів");
  return data;
}

const sendJson = (method, path, body) =>
  call(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function show(id) {
  for (const section of document.querySelectorAll("section")) section.hidden = section.id !== id;
}

async function showList() {
  const notes = await call("/notes");
  $("notes").replaceChildren(...notes.map((note) => {
    const done = document.createElement("input");
    done.type = "checkbox";
    done.checked = note.done;
    done.ariaLabel = `Виконано: ${note.title}`;
    done.onchange = () => act(() => sendJson("PATCH", `/notes/${note.id}`, { done: done.checked }));

    const link = document.createElement("a");
    link.href = `/my/${note.id}`;
    link.textContent = note.title;                 // textContent, а не innerHTML: назва — це текст, а не розмітка

    const item = document.createElement("li");
    item.append(done, " ", link);
    return item;
  }));
  show("list");
}

async function showNote(id) {
  const note = await call(`/notes/${id}`);
  $("title").textContent = note.title;
  $("text").textContent = note.content;
  show("note");
}

// Що показати, вирішує адреса: / — список, /my/4 — нотатка 4
async function render() {
  const note = location.pathname.match(/^\/my\/(\d+)$/);
  $("notes").replaceChildren();                    // після виходу на сторінці не лишається чужих назв
  if (!sessionStorage.getItem(TOKEN)) show("login");
  else if (location.pathname === "/") await showList();
  else if (note) await showNote(note[1]);
  else show("missing");
}

// Виконати дію, перемалювати сторінку, помилку показати словами
async function act(action) {
  let problem = "";
  try { await action(); } catch (error) { problem = error.message; }
  try { await render(); } catch (error) { problem = error.message; if (!sessionStorage.getItem(TOKEN)) show("login"); }
  $("message").textContent = problem;
}

$("login-form").onsubmit = (event) => {
  event.preventDefault();
  act(async () => {
    const form = new URLSearchParams(new FormData(event.target));       // /token чекає форму, а не JSON
    const { access_token } = await call("/token", { method: "POST", body: form });
    sessionStorage.setItem(TOKEN, access_token);
  });
};

$("add-form").onsubmit = (event) => {
  event.preventDefault();
  act(async () => {
    await sendJson("POST", "/notes", { title: event.target.title.value });
    event.target.reset();
  });
};

$("logout").onclick = () => act(async () => sessionStorage.removeItem(TOKEN));

act(async () => {});                               // перший показ
