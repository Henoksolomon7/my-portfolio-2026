
const $ = s => document.querySelector(s);

const FILES = ["photo", "cvUrl", "reelUrl", "thumbnail", "video"];

const LONG = [
  "contactIntro", "footerText", "bio", "description",
  "summary", "subtitle", "headline"
];

const LABELS = {
  workHeading: "Work section heading",
  aboutHeading: "About section heading",
  skillsHeading: "Skills section heading",
  servicesHeading: "Services section heading",
  contactHeading: "Contact section heading",
  contactIntro: "Contact introduction",
  footerText: "Footer text",
  budgets: "Budget options",
  fullName: "Full name",
  cvUrl: "CV file (PDF)",
  reelUrl: "Showreel video",
  c1: "Accent colour",
  c2: "Background colour",
  level: "Skill level (0 to 100)",
  url: "Link",
  icon: "Icon name (from lucide.dev)",
  thumbnail: "Thumbnail image",
  video: "Video file"
};

const SECTIONS = {
  overview: "Dashboard",
  site: "Site text",
  profile: "Profile",
  projects: "Projects",
  categories: "Categories",
  experience: "Experience",
  tools: "Tools & skills",
  services: "Services",
  contacts: "Contacts",
  inquiries: "Inquiries"
};

let content, shape, inquiries = [], page = "overview", dirty = false, timer;

function h(tag, props = {}, ...kids) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
}

const cap = k => LABELS[k] || k[0].toUpperCase() + k.slice(1);

const toast = text => {
  $("#toast").textContent = text;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 4000);
};

const mark = value => {
  dirty = value;
  $("#save").disabled = !value;
  $("#state").textContent = value ? "Unsaved changes" : "";
};

const changed = () => mark(true);

const signedIn = yes => {
  $("#login").hidden = yes;
  $("#app").hidden = !yes;
};

const blank = v => Array.isArray(v) ? []
  : typeof v === "object"
    ? Object.fromEntries(
        Object.entries(v).map(([k, x]) => [
          k,
          k === "c1" ? "#ff5c35"
            : k === "c2" ? "#2a1710"
            : k === "category" ? content.categories[0] || ""
            : blank(x)
        ])
      )
    : typeof v === "number" ? 0 : "";

async function api(url, method = "GET", body) {
  const isFile = body instanceof FormData;

  const headers = {
    "X-Admin": "1",
    ...(body && !isFile && {
      "Content-Type": "application/json"
    })
  };

  const res = await fetch(url, {
    method,
    headers,
    body: isFile ? body : body && JSON.stringify(body)
  });

  if (res.status === 401 && url !== "/api/login") {
    signedIn(false);
  }

  if (!res.ok) {
    throw new Error(res.status);
  }

  return res.json();
}

// Delete buttons need a second click.
function danger(text, action) {
  return h("button", {
    type: "button",
    className: "danger",
    textContent: text,
    onclick: e => {
      if (e.target.dataset.sure) return action();

      e.target.dataset.sure = 1;
      e.target.textContent = "Click again to confirm";

      setTimeout(() => {
        delete e.target.dataset.sure;
        e.target.textContent = text;
      }, 3000);
    }
  });
}

function input(parent, key, kind) {
  const value = parent[key];
  let node;

  if (key === "category") {
    const options = content.categories.includes(value)
      ? content.categories
      : [value, ...content.categories];

    node = h("select", {},
      ...options.map(c =>
        h("option", {
          value: c,
          textContent: c || "Choose a category"
        })
      )
    );
  } else {
    node = h(LONG.includes(key) ? "textarea" : "input");

    if (typeof kind === "number") node.type = "number";
    if (key === "c1" || key === "c2") node.type = "color";
  }

  node.value = value ?? "";

  node.oninput = () => {
    parent[key] = typeof kind === "number"
      ? Number(node.value)
      : node.value;

    changed();
  };

  const label = h(
    "label",
    {
      className: LONG.includes(key) || FILES.includes(key)
        ? "wide"
        : ""
    },
    typeof key === "number" ? "Name" : cap(key),
    node
  );

  if (!FILES.includes(key)) return label;

  const preview = h("div");

  const show = () => preview.replaceChildren(
    ...(/\.(jpe?g|png|webp)$/i.test(node.value)
      ? [
          h("img", {
            className: "preview",
            src: node.value,
            alt: "Preview"
          })
        ]
      : /\.(mp4|webm)$/i.test(node.value)
        ? [
            h("video", {
              className: "preview",
              src: node.value,
              controls: true
            })
          ]
        : [])
  );

  const picker = h("input", {
    type: "file",
    accept: key === "cvUrl"
      ? ".pdf"
      : key === "video" || key === "reelUrl"
        ? ".mp4,.webm"
        : ".jpg,.jpeg,.png,.webp"
  });

  // Upload selected files.
  picker.onchange = async () => {
    const file = picker.files[0];
    if (!file) return;

    const isVideo = key === "video" || key === "reelUrl";

    // Direct browser-to-Cloudinary video upload.
    if (isVideo) {
      if (file.size > 200 * 1024 * 1024) {
        toast("Video must be 200 MB or smaller.");
        picker.value = "";
        return;
      }

      toast("Preparing secure video upload…");

      try {
        // Request a secure signature from Flask.
        const signed = await api(
          "/api/admin/video-signature",
          "POST",
          {}
        );

        const chunkSize = 6 * 1024 * 1024;
        const uploadId = crypto.randomUUID();

        const uploadUrl =
          `https://api.cloudinary.com/v1_1/${signed.cloud_name}/video/upload`;

        let start = 0;
        let result = null;

        // Upload the video in chunks.
        while (start < file.size) {
          const end = Math.min(
            start + chunkSize,
            file.size
          ) - 1;

          const chunk = file.slice(start, end + 1);

          const form = new FormData();

          form.append("file", chunk, file.name);
          form.append("api_key", signed.api_key);
          form.append("timestamp", signed.timestamp);
          form.append("signature", signed.signature);
          form.append("folder", signed.folder);

          const response = await fetch(uploadUrl, {
            method: "POST",
            headers: {
              "X-Unique-Upload-Id": uploadId,
              "Content-Range": `bytes ${start}-${end}/${file.size}`
            },
            body: form
          });

          const data = await response.json();

          if (!response.ok) {
            throw new Error(
              data.error?.message || "Cloudinary upload failed."
            );
          }

          result = data;
          start = end + 1;

          const percent = Math.round(
            (start / file.size) * 100
          );

          toast(`Uploading video… ${percent}%`);
        }

        if (!result || !result.secure_url) {
          throw new Error(
            "Cloudinary did not return a video URL."
          );
        }

        node.value = result.secure_url;
        node.oninput();
        show();

        toast("Video uploaded. Save changes to publish it.");

      } catch (error) {
        console.error("Video upload failed:", error);
        toast(error.message || "Video upload failed. Please try again.");
      }

    } else {
      // Existing server upload for images and PDF files.
      const form = new FormData();
      form.append("file", file);

      toast("Uploading…");

      try {
        node.value = (
          await api("/api/admin/upload", "POST", form)
        ).url;

        node.oninput();
        show();

        toast("Uploaded. Save changes to publish it.");

      } catch (error) {
        console.error("File upload failed:", error);
        toast("Upload failed. Check the file type.");
      }
    }
  };

  show();
  label.append(picker, preview);

  return label;
}

const fields = (object, kinds) =>
  h("div", {
    className: "fields"
  },
    ...Object.keys(kinds).map(k =>
      Array.isArray(kinds[k])
        ? h("div", {
            className: "wide"
          }, list(object[k], kinds[k][0], cap(k)))
        : input(object, k, kinds[k])
    )
  );

function list(items, kind, name, open) {
  const box = h("div");

  const draw = openIndex => {
    box.replaceChildren(
      h("h2", {
        textContent: `${name} (${items.length})`
      })
    );

    items.forEach((item, i) => {
      const move = step => {
        [items[i], items[i + step]] =
          [items[i + step], items[i]];

        changed();
        draw(i + step);
      };

      const tools = h("div", {
        className: "tools"
      },
        h("button", {
          type: "button",
          textContent: "Move up",
          disabled: i === 0,
          onclick: () => move(-1)
        }),
        h("button", {
          type: "button",
          textContent: "Move down",
          disabled: i === items.length - 1,
          onclick: () => move(1)
        }),
        danger("Delete", () => {
          items.splice(i, 1);
          changed();
          draw();
        })
      );

      if (typeof kind !== "object") {
        const field = input(items, i, kind);

        if (items === content.categories) {
          const node = field.querySelector("input");
          const save = node.oninput;

          node.oninput = () => {
            const old = items[i];

            save();

            content.projects.forEach(p => {
              if (p.category === old) {
                p.category = items[i];
              }
            });
          };
        }

        box.append(
          h("div", {
            className: "card"
          }, field, tools)
        );

        return;
      }

      const title = h("span", {
        textContent:
          item.title ||
          item.name ||
          item.role ||
          item.group ||
          item.label ||
          "New item"
      });

      const thumb = item.thumbnail
        ? h("img", {
            src: item.thumbnail,
            alt: ""
          })
        : item.c1 !== undefined
          ? h("i", {
              className: "swatch"
            })
          : "";

      if (thumb.className === "swatch") {
        thumb.style.background =
          `linear-gradient(135deg,${item.c1},${item.c2})`;
      }

      const card = h("details", {
        className: "card",
        open: i === openIndex
      },
        h("summary", {}, thumb, title),
        fields(item, kind),
        tools
      );

      box.append(card);
    });

    box.append(
      h("button", {
        type: "button",
        className: "primary",
        textContent: "Add new",
        onclick: () => {
          items.push(blank(kind));
          changed();
          draw(items.length - 1);
        }
      })
    );
  };

  draw(open);
  return box;
}

function inquiryList() {
  const results = h("div");

  const search = h("input", {
    type: "search",
    placeholder: "Search by name, email or message",
    ariaLabel: "Search inquiries"
  });

  const draw = () => {
    const q = search.value.toLowerCase();

    const found = inquiries.filter(x =>
      `${x.name} ${x.email} ${x.message}`
        .toLowerCase()
        .includes(q)
    );

    results.replaceChildren(
      ...found.map(x =>
        h("article", {
          className: "card"
        },
          h("strong", {
            textContent: x.name
          }),
          h("p", {
            textContent:
              `${x.email} | ${x.type || "No type"} | ` +
              `${x.budget || "No budget"} | ` +
              `${new Date(x.date).toLocaleString()}`
          }),
          h("p", {
            className: "message",
            textContent: x.message
          }),
          h("div", {
            className: "tools"
          },
            h("a", {
              className: "button",
              textContent: "Reply by email",
              href: `mailto:${encodeURIComponent(x.email)}`
            }),
            danger("Delete", async () => {
              try {
                await api(
                  `/api/admin/inquiries/${x.id}`,
                  "DELETE"
                );

                inquiries = inquiries.filter(y => y !== x);
                render();
                toast("Inquiry deleted.");

              } catch {
                toast("Could not delete the inquiry.");
              }
            })
          )
        )
      )
    );

    if (!found.length) {
      results.append(
        h("p", {
          textContent: q
            ? "No inquiries match your search."
            : "New messages from your contact form will appear here."
        })
      );
    }
  };

  search.oninput = draw;
  draw();

  return h("div", {},
    search,
    h("h2", {
      textContent: "Messages"
    }),
    results
  );
}

function go(next, open) {
  page = next;
  render(open);
  scrollTo(0, 0);
}

function dashboard() {
  const action = (text, run) =>
    h("button", {
      type: "button",
      textContent: text,
      onclick: run
    });

  const panel = (title, ...kids) =>
    h("section", {
      className: "card"
    },
      h("h2", {
        textContent: title
      }),
      ...kids
    );

  const todo = [
    [!content.profile.photo, "Add your photograph", "profile"],
    [!content.profile.cvUrl, "Upload your CV", "profile"],
    [!content.profile.reelUrl, "Upload your showreel", "profile"],
    [content.projects.some(p => !p.video),
      "Add videos to projects that have none", "projects"],
    [content.contacts.some(c =>
      /example|yourhandle|000 000|Your /.test(c.value)
    ), "Replace sample contact details", "contacts"]
  ].filter(t => t[0]);

  return h("div", {},
    h("div", {
      className: "stats"
    },
      ...["projects", "services", "categories", "inquiries"].map(id =>
        h("button", {
          className: "stat",
          onclick: () => go(id)
        },
          h("b", {
            textContent:
              (id === "inquiries" ? inquiries : content[id]).length
          }),
          SECTIONS[id]
        )
      )
    ),

    h("div", {
      className: "columns"
    },
      panel("Quick actions",
        h("div", {
          className: "actions"
        },
          action("Add a project", () => {
            content.projects.push({
              ...blank(shape.projects[0]),
              year: new Date().getFullYear()
            });

            changed();
            go("projects", content.projects.length - 1);
          }),
          action("Edit profile", () => go("profile")),
          action("Edit site text", () => go("site")),
          action("Update contacts", () => go("contacts"))
        )
      ),

      panel("Still to add",
        ...(todo.length
          ? todo.map(([, text, id]) =>
              h("div", {
                className: "actions"
              },
                action(text, () => go(id))
              )
            )
          : [
              h("p", {
                textContent:
                  "Your portfolio has everything on the checklist."
              })
            ])
      )
    ),

    panel("Latest inquiries",
      ...(inquiries.length
        ? inquiries.slice(0, 3).map(x =>
            h("p", {
              textContent:
                `${x.name}: ${x.message.slice(0, 90)}`
            })
          )
        : [
            h("p", {
              textContent: "No inquiries yet."
            })
          ]),

      h("div", {
        className: "tools"
      },
        action("Open inbox", () => go("inquiries"))
      )
    )
  );
}

function render(open) {
  $("#title").textContent = SECTIONS[page];

  $("#nav").replaceChildren(
    ...Object.entries(SECTIONS).map(([id, label]) =>
      h("button", {
        type: "button",
        ariaCurrent: id === page ? "page" : null,
        onclick: () => {
          page = id;
          render();
        }
      },
        label,
        id === "inquiries" && inquiries.length
          ? h("span", {
              textContent: inquiries.length
            })
          : ""
      )
    )
  );

  let view;

  if (page === "overview") {
    view = dashboard();
  } else if (page === "inquiries") {
    view = inquiryList();
  } else if (page === "profile" || page === "site") {
    view = h("div", {
      className: "card"
    },
      fields(content[page], shape[page])
    );
  } else {
    view = list(
      content[page],
      shape[page][0],
      SECTIONS[page],
      open
    );
  }

  $("#view").replaceChildren(view);
}

async function load() {
  const data = await api("/api/admin");

  ({ template: shape, inquiries } = data);

  content = {
    ...structuredClone(shape),
    ...data.content
  };

  mark(false);
  signedIn(true);
  render();
}

$("#login").onsubmit = async e => {
  e.preventDefault();

  $("#loginError").textContent = "";

  try {
    await api("/api/login", "POST", {
      password: $("#password").value
    });

    $("#password").value = "";

    // Keep unsaved edits if the session expired while working.
    if (content && dirty) {
      signedIn(true);
    } else {
      await load();
    }

  } catch (err) {
    $("#loginError").textContent =
      err.message === "401"
        ? "Wrong password."
        : "Server error. Check the terminal.";
  }
};

$("#save").onclick = async () => {
  $("#save").disabled = true;

  try {
    await api(
      "/api/admin/content",
      "PUT",
      content
    );

    mark(false);
    toast("Changes saved.");

  } catch {
    mark(true);
    toast("Changes were not saved. Try again.");
  }
};

$("#logout").onclick = async () => {
  await api("/api/logout", "POST");
  mark(false);
  location.reload();
};

onbeforeunload = e => {
  if (dirty) e.preventDefault();
};

load().catch(() => signedIn(false));
