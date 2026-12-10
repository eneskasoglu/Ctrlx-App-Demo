// SPDX-FileCopyrightText: Bosch Rexroth AG
//
// SPDX-License-Identifier: MIT

// Browse the ctrlX Data Layer tree level by level.
// The page defines browseToken and a <div id="browse-tree">.
// Clicking a node expands it and copies its address into all enabled input[name=node] fields.

function browseLoad(path, container) {
    const url = "/python-webserver/api/browse?token=" + encodeURIComponent(browseToken)
        + "&path=" + encodeURIComponent(path);
    fetch(url)
        .then(response => response.json())
        .then(data => {
            container.textContent = "";
            if (data.result !== "OK") {
                container.textContent = data.result;
                return;
            }
            data.nodes.forEach(name => {
                const nodePath = path ? path + "/" + name : name;
                const item = document.createElement("div");
                const label = document.createElement("span");
                const children = document.createElement("div");
                label.textContent = "+ " + name;
                label.style.cursor = "pointer";
                children.style.paddingLeft = "16px";
                label.onclick = () => browseSelect(nodePath, label, children);
                item.appendChild(label);
                item.appendChild(children);
                container.appendChild(item);
            });
        })
        .catch(error => { container.textContent = "Browse failed: " + error; });
}

function browseSelect(path, label, children) {
    document.querySelectorAll("input[name=node]").forEach(input => {
        if (!input.disabled) {
            input.value = path;
        }
    });
    if (children.childElementCount > 0 || children.textContent) {
        children.textContent = "";
        label.textContent = "+" + label.textContent.substring(1);
    } else {
        label.textContent = "-" + label.textContent.substring(1);
        browseLoad(path, children);
    }
}

browseLoad("", document.getElementById("browse-tree"));
