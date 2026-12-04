const byId = id => document.getElementById(id);
const form = byId("run-form");
const controls = byId("run-controls");
const source = byId("custom-source");
const statusMessage = byId("status");
const results = byId("results");
const rows = byId("tests");
const toggleTests = byId("toggle-tests");
const visibleTests = 10;
byId("about-button").onclick = () => byId("about").showModal();
const sources = { initial: "Исходный набор", symbolic: "Решатель", fuzz: "Фаззер" };
const pathStatuses = {
    reachable: "Путь пройден",
    unreachable: "Путь недостижим",
    unfinished: "Проверка не завершена",
    limit: "Достигнут лимит запуска",
};
let lastRun;

function showStatus(message, isError = false) {
    statusMessage.textContent = message;
    statusMessage.classList.toggle("error", isError);
}

function appendText(parent, tag, text) {
    const element = document.createElement(tag);
    element.textContent = text;
    parent.append(element);
    return element;
}

function fillList(sectionId, listId, items) {
    byId(sectionId).hidden = items.length === 0;
    const list = byId(listId);
    list.replaceChildren();
    for (const item of items) {
        appendText(list, "li", item);
    }
}

function showMoreTests(expanded) {
    for (const row of Array.from(rows.rows).slice(visibleTests)) {
        row.hidden = !expanded;
    }
    toggleTests.setAttribute("aria-expanded", expanded);
    toggleTests.textContent = expanded ? "Свернуть список" : "Показать все проверки";
}

function showResults(report) {
    const info = report.summary;
    byId("coverage").textContent = info.total
        ? `${info.covered} из ${info.total} (${info.coverage_percent} %)`
        : "Условий нет";
    byId("test-count").textContent = info.tests;
    byId("solver-summary").textContent =
        `Начальное число: ${report.seed}. Запросов к решателю: ${info.solver_calls}. Время: ${info.duration_ms} мс.`;
    fillList("branch-details", "branches", report.branches.map(branch =>
        `${branch.condition} (строка ${branch.line}, ${branch.id})`
    ));
    fillList("path-details", "paths", report.paths.map(path =>
        `${pathStatuses[path.status]} (${path.conditions.join(", ") || "без условий"})`
    ));

    rows.replaceChildren();
    for (const test of report.tests) {
        const row = rows.insertRow();
        const inputs = Object.entries(test.inputs).map(([name, value]) => `${name} = ${value}`);
        appendText(row, "td", inputs.join(", "));
        appendText(row, "td", test.actual);
        const cell = row.insertCell();
        const path = test.branches.concat(test.path);
        if (path.length) {
            const hint = appendText(cell, "span", "");
            hint.className = "hint";
            const button = appendText(hint, "button", sources[test.source]);
            button.className = "hint-trigger";
            button.type = "button";
            const text = appendText(hint, "span", path.join(", "));
            text.className = "hint-text";
            text.id = "test-hint-" + rows.rows.length;
            text.setAttribute("role", "tooltip");
            button.setAttribute("aria-describedby", text.id);
        } else {
            cell.textContent = sources[test.source];
        }
    }

    toggleTests.hidden = report.tests.length <= visibleTests;
    showMoreTests(false);
    results.hidden = false;
    byId("results-title").focus();
}

form.addEventListener("submit", async event => {
    event.preventDefault();
    const seed = byId("seed");
    const input = {
        source: source.value,
        minimum: byId("minimum").valueAsNumber,
        maximum: byId("maximum").valueAsNumber,
        mode: new FormData(form).get("mode"),
        seed: Number(seed.value || seed.defaultValue),
    };
    if (!Number.isSafeInteger(input.seed)) {
        showStatus("Введите целое начальное число допустимого размера.", true);
        seed.focus();
        return;
    }

    controls.disabled = true;
    results.hidden = true;
    showStatus("Проверка выполняется.");
    const fallback = "Сервер не выполнил запуск. Проверьте, работает ли приложение.";
    try {
        const response = await fetch("/api/runs", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(input),
        });
        const data = await response.json();
        if (response.ok) {
            lastRun = data;
            showResults(data.result);
            showStatus("");
        } else {
            showStatus(typeof data.detail === "string" ? data.detail : fallback, true);
        }
    } catch {
        showStatus(fallback, true);
    } finally {
        controls.disabled = false;
    }
});

function download(content, name, type) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId("download-json").onclick = () => {
    const report = lastRun.result;
    download(JSON.stringify(report, null, 2) + "\n", `${report.function}-${report.mode}.json`, "application/json");
};

byId("download-pytest").onclick = () => {
    download(lastRun.pytest, `test_${lastRun.result.function}.py`, "text/x-python;charset=utf-8");
};

let leaveEditor = false;
source.onkeydown = event => {
    const indent = event.key === "Tab" && !leaveEditor
        && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey;
    leaveEditor = event.key === "Escape";
    if (indent) {
        event.preventDefault();
        const start = source.selectionStart;
        const end = source.selectionEnd;
        if (source.value.length - (end - start) + 4 <= source.maxLength) {
            source.setRangeText("    ", start, end, "end");
        }
    }
};
source.onblur = () => { leaveEditor = false; };
toggleTests.onclick = () => showMoreTests(toggleTests.getAttribute("aria-expanded") === "false");

function openHint(event) {
    const hint = event.target.closest(".hint");
    if (hint && !hint.contains(event.relatedTarget)) {
        hint.classList.remove("dismissed");
    }
}

document.addEventListener("pointerover", openHint);
document.addEventListener("focusin", openHint);
document.addEventListener("click", event => {
    const button = event.target.closest(".hint-trigger");
    if (button) {
        button.closest(".hint").classList.remove("dismissed");
        button.focus();
    }
});
document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
        for (const hint of document.querySelectorAll(".hint:hover, .hint:focus-within")) {
            hint.classList.add("dismissed");
        }
    }
});
