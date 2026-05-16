const dashboard = document.querySelector("[data-dashboard]");

if (dashboard) {
    const taskList = document.getElementById("task-list");
    const form = document.getElementById("task-form");
    const formTitle = document.querySelector("[data-form-title]");
    const submitButton = document.getElementById("submit-button");
    const cancelEditButton = document.getElementById("cancel-edit");
    const taskIdInput = document.getElementById("task-id");
    const titleInput = document.getElementById("title");
    const descriptionInput = document.getElementById("description");
    const statusInput = document.getElementById("status");
    const priorityInput = document.getElementById("priority");
    const dueDateInput = document.getElementById("due_date");

    let tasks = JSON.parse(taskList.dataset.initialTasks || "[]");

    const stats = {
        total: document.getElementById("total-count"),
        progress: document.getElementById("progress-count"),
        done: document.getElementById("done-count"),
        high: document.getElementById("high-count"),
    };

    function escapeHtml(value) {
        return value
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#39;");
    }

    function formatStatus(status) {
        return status.replace("_", " ");
    }

    function updateStats() {
        stats.total.textContent = tasks.length;
        stats.progress.textContent = tasks.filter((task) => task.status === "in_progress").length;
        stats.done.textContent = tasks.filter((task) => task.status === "done").length;
        stats.high.textContent = tasks.filter((task) => task.priority === "high").length;
    }

    function renderTasks() {
        if (!tasks.length) {
            taskList.innerHTML = `
                <div class="empty-state">
                    <h3>No tasks yet</h3>
                    <p>Create your first task to start tracking work, priorities, and due dates.</p>
                </div>
            `;
            updateStats();
            return;
        }

        taskList.innerHTML = tasks.map((task) => `
            <article class="task-card">
                <div>
                    <div class="task-meta">
                        <span class="pill status-${escapeHtml(task.status)}">${escapeHtml(formatStatus(task.status))}</span>
                        <span class="pill priority-${escapeHtml(task.priority)}">${escapeHtml(task.priority)} priority</span>
                        ${task.due_date ? `<span class="pill">Due ${escapeHtml(task.due_date)}</span>` : ""}
                    </div>
                </div>
                <div>
                    <h3>${escapeHtml(task.title)}</h3>
                    <p>${escapeHtml(task.description || "No description added.")}</p>
                </div>
                <div class="task-actions">
                    <button type="button" class="button button-secondary" data-action="edit" data-id="${task.id}">Edit</button>
                    <button type="button" class="button button-secondary" data-action="cycle-status" data-id="${task.id}">Advance status</button>
                    <button type="button" class="button button-ghost" data-action="delete" data-id="${task.id}">Delete</button>
                </div>
            </article>
        `).join("");

        updateStats();
    }

    function resetForm() {
        form.reset();
        taskIdInput.value = "";
        statusInput.value = "todo";
        priorityInput.value = "medium";
        formTitle.textContent = "Create a new task";
        submitButton.textContent = "Save task";
        cancelEditButton.classList.add("hidden");
    }

    async function fetchTasks() {
        const response = await fetch("/api/tasks");
        if (!response.ok) {
            return;
        }
        const data = await response.json();
        tasks = data.tasks;
        renderTasks();
    }

    async function submitTask(payload, taskId = "") {
        const method = taskId ? "PUT" : "POST";
        const endpoint = taskId ? `/api/tasks/${taskId}` : "/api/tasks";

        const response = await fetch(endpoint, {
            method,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });

        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || "Something went wrong.");
        }

        await fetchTasks();
        resetForm();
    }

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const payload = {
            title: titleInput.value.trim(),
            description: descriptionInput.value.trim(),
            status: statusInput.value,
            priority: priorityInput.value,
            due_date: dueDateInput.value,
        };

        try {
            await submitTask(payload, taskIdInput.value);
        } catch (error) {
            window.alert(error.message);
        }
    });

    cancelEditButton.addEventListener("click", resetForm);

    taskList.addEventListener("click", async (event) => {
        const button = event.target.closest("button[data-action]");
        if (!button) {
            return;
        }

        const task = tasks.find((item) => item.id === Number(button.dataset.id));
        if (!task) {
            return;
        }

        if (button.dataset.action === "edit") {
            taskIdInput.value = task.id;
            titleInput.value = task.title;
            descriptionInput.value = task.description;
            statusInput.value = task.status;
            priorityInput.value = task.priority;
            dueDateInput.value = task.due_date;
            formTitle.textContent = "Edit task";
            submitButton.textContent = "Update task";
            cancelEditButton.classList.remove("hidden");
            titleInput.focus();
            return;
        }

        if (button.dataset.action === "delete") {
            const response = await fetch(`/api/tasks/${task.id}`, { method: "DELETE" });
            if (response.ok) {
                await fetchTasks();
                if (Number(taskIdInput.value) === task.id) {
                    resetForm();
                }
            }
            return;
        }

        if (button.dataset.action === "cycle-status") {
            const nextStatus =
                task.status === "todo" ? "in_progress" :
                task.status === "in_progress" ? "done" :
                "todo";

            const response = await fetch(`/api/tasks/${task.id}/status`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status: nextStatus }),
            });

            if (response.ok) {
                await fetchTasks();
            }
        }
    });

    renderTasks();
    window.setInterval(fetchTasks, 15000);
}
