"use strict";

const form = document.querySelector("#story-form");
const files = document.querySelector("#reference-files");
const referencePanel = document.querySelector("#reference-fields");
const referenceList = document.querySelector("#reference-list");
const preview = document.querySelector("#preview");
const previewCount = document.querySelector("#preview-count");
const results = document.querySelector("#generated-results");
const sampleArt = document.querySelector("#sample-art");
const sampleCaptions = document.querySelector("#sample-captions");
const generate = document.querySelector("#generate");
const formError = document.querySelector("#form-error");
const sourceStory = document.querySelector("#source-story");
const storyScenes = document.querySelector("#story-scenes");
const generateStoryboard = document.querySelector("#generate-storyboard");
const storyboardStatus = document.querySelector("#storyboard-status");
const storyboardError = document.querySelector("#storyboard-error");
const exportDialog = document.querySelector("#export-dialog");
const exportButton = document.querySelector("#confirm-export");
const exportError = document.querySelector("#export-error");
const printStory = document.querySelector("#print-story");
const sampleImage = "assets/yellow-hoodie.webp";
const storyTitle = "森林里的回声";
const sampleFrames = Array.from(sampleCaptions.children, (item, index) => ({
  src: sampleImage,
  caption: item.textContent,
  crop: [[1, .5, .51], [1.37, .67, .42], [1.25, .31, .61], [1.1, .63, .69]][index]
}));

let frames = sampleFrames;
let resultLayout = "four";
let resultFont = "system";
let referenceUrls = [];

function element(tag, props = {}) {
  return Object.assign(document.createElement(tag), props);
}

function message(target, value = "") {
  target.textContent = value;
  target.hidden = !value;
}

async function postJson(url, payload, fallback) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const output = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof output.detail === "string" ? output.detail : fallback);
  }
  return output;
}

function parseCharacterDefinition(value) {
  const lines = value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  const match = /^\[([^\[\]]+)\]\s*(\S.*)$/.exec(lines[0] ?? "");
  if (lines.length !== 1 || !match) {
    throw new Error("请用「[角色名] 外观描述」定义且只定义一个主角。");
  }
  return { display_name: match[1], token: "Protagonist", description_zh: match[2] };
}

function chineseScenes(value) {
  return value.split(/\r?\n/).map(line => line.trim()).filter(Boolean).map((caption_zh, offset) => ({
    scene_id: "scene-" + (offset + 1),
    index: offset + 1,
    caption_zh
  }));
}

function addParameter(container, { name, label, min, max, step, value, hint, random = false }) {
  const row = element("div", { className: "parameter" });
  const head = element("div", { className: "parameter-head" });
  const inputLabel = element("label", { htmlFor: name, textContent: label });
  const controls = element("div", { className: "parameter-value" });
  const number = element("input", {
    type: "number", id: name, name, min, max, step, value, required: true,
    className: random ? "number seed-value" : "number"
  });
  const slider = element("input", { type: "range", min, max, step, value, className: "range" });
  slider.setAttribute("aria-label", label + "滑块");

  function update(fromSlider = false) {
    if (fromSlider) number.value = slider.value;
    if (number.validity.valid) slider.value = number.value;
    slider.style.setProperty("--fill", ((Number(slider.value) - min) / (max - min) * 100) + "%");
    if (name === "strength") document.querySelector("#strength-note").value = slider.value + "%";
  }

  slider.addEventListener("input", () => update(true));
  number.addEventListener("input", () => update());
  controls.append(number);
  if (random) {
    const randomize = element("button", { type: "button", className: "pill blue random", textContent: "⟳ 随机" });
    randomize.addEventListener("click", () => {
      number.value = crypto.getRandomValues(new Uint32Array(1))[0] & 0x7fffffff;
      update();
    });
    controls.append(randomize);
  }

  head.append(inputLabel, controls);
  row.append(head, slider, element("small", { textContent: hint ?? (min + "–" + max + " · 步长 " + step) }));
  document.querySelector(container).append(row);
  update();
}

const STORY_LIMITS = Object.freeze({ minScenes: 4, maxScenes: 6 });
const beforeLayout = [
  { name: "attention32", label: "配对注意力 · 32 × 32", min: 0, max: 1, step: .1, value: .5 },
  { name: "attention64", label: "配对注意力 · 64 × 64", min: 0, max: 1, step: .1, value: .5 },
  { name: "identity", label: "身份图像数量", min: 1, max: 4, step: 1, value: 2 },
  { name: "seed", label: "随机种子", min: -1, max: 2147483647, step: 1, value: 42, random: true },
  { name: "steps", label: "采样步数", min: 20, max: 100, step: 1, value: 35 },
  { name: "height", label: "图像高度", min: 256, max: 1024, step: 32, value: 768 },
  { name: "width", label: "图像宽度", min: 256, max: 1024, step: 32, value: 768 }
];
beforeLayout.forEach(parameter => addParameter("#parameters-before-layout", parameter));
addParameter("#parameters-after-layout", { name: "guidance", label: "引导系数", min: .1, max: 10, step: .1, value: 5 });
addParameter("#reference-parameters", { name: "strength", label: "参考图风格强度", min: 15, max: 50, step: 1, value: 20, hint: "15–50% · 步长 1" });

function updateReferenceMode() {
  const enabled = form.elements.mode.value === "reference";
  referencePanel.hidden = !enabled;
  files.disabled = !enabled;
}

function renderReferences() {
  referenceUrls.forEach(url => URL.revokeObjectURL(url));
  referenceUrls = Array.from(files.files, file => URL.createObjectURL(file));
  referenceList.replaceChildren(...referenceUrls.map((src, index) => element("img", { src, alt: files.files[index].name })));
  if (referenceUrls.length) {
    const clear = element("button", { className: "close", type: "button", textContent: "×" });
    clear.setAttribute("aria-label", "移除参考图");
    clear.addEventListener("click", () => { files.value = ""; renderReferences(); });
    referenceList.append(clear);
  }
}

form.addEventListener("change", updateReferenceMode);
files.addEventListener("change", renderReferences);
document.querySelector("#enable-reference").addEventListener("click", () => {
  form.elements.mode.value = "reference";
  updateReferenceMode();
  referencePanel.scrollIntoView({ block: "nearest" });
  files.click();
});

generateStoryboard.addEventListener("click", async () => {
  message(storyboardError);
  const previousStatus = storyboardStatus.textContent;
  try {
    const protagonist = parseCharacterDefinition(form.elements.character.value);
    if (!sourceStory.value.trim()) throw new Error("请先填写故事原文。");
    generateStoryboard.disabled = true;
    generateStoryboard.textContent = "正在生成…";
    storyboardStatus.textContent = "正在把故事拆分为中文分镜…";
    const output = await postJson("/api/storyboard", {
      source_story: sourceStory.value.trim(),
      protagonist
    }, "分镜服务暂不可用，请检查终端。");
    if (!Array.isArray(output.scenes) || output.scenes.length < STORY_LIMITS.minScenes ||
        output.scenes.length > STORY_LIMITS.maxScenes) {
      throw new Error("分镜服务没有返回 4–6 幅有效分镜。");
    }
    storyScenes.value = output.scenes.map(scene => scene.caption_zh).join("\n");
    storyboardStatus.textContent = "已生成 " + output.scenes.length + " 幅中文分镜，可以继续手动修改。";
    storyScenes.focus();
  } catch (error) {
    storyboardStatus.textContent = previousStatus;
    message(storyboardError, error instanceof TypeError ? "无法连接本地网页服务。" : error.message);
  } finally {
    generateStoryboard.textContent = "生成分镜";
    generateStoryboard.disabled = false;
  }
});

function validateStory(data) {
  const characters = data.get("character").split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  const tags = characters.map(line => /^\[([^\[\]]+)\]\s*\S/.exec(line)?.[1]);
  const lines = data.get("story").split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  const identity = Number(data.get("identity"));
  if (characters.length !== 1 || tags.some(tag => !tag)) {
    throw new Error("请用「[角色名] 外观描述」定义且只定义一个主角。");
  }
  if (lines.length < STORY_LIMITS.minScenes || lines.length > STORY_LIMITS.maxScenes) {
    throw new Error("故事需要 4–6 幅分镜，每行代表一幅。");
  }
  if (tags.some(tag => lines.filter(line =>
    line.split("#")[0].includes("[" + tag + "]")).length < identity)) {
    throw new Error("主角在分镜中出现的次数不能少于角色身份参考帧数。");
  }
  if (lines.slice(0, identity).some(line => line.split("#")[0].includes("[NC]"))) {
    throw new Error("前 " + identity + " 幅作为参考帧，不能使用 [NC]。");
  }
  if (data.get("mode") === "reference") {
    if (files.files.length !== 1) throw new Error("单主角参考图模式需要且只需要上传一张参考图。");
    if (Array.from(files.files).some(file => file.size > 10 * 1024 * 1024)) {
      throw new Error("每张参考图需小于 10 MB。");
    }
  } else {
    data.delete("references");
  }
  data.set("character", characters.join("\n"));
  data.set("story", lines.join("\n"));
}

function frameFigure(frame, font, ratio = "original") {
  const figure = element("figure");
  const caption = element("figcaption", { textContent: frame.caption });
  const image = element("img", { src: frame.src, alt: frame.caption });
  if (frame.crop) {
    const [zoom, x, y] = frame.crop;
    const sample = element("div", { className: "sample-print-image" });
    sample.style.background = 'url("' + frame.src + '") ' + x * 100 + '% ' + y * 100 + '% / ' + zoom * 100 + '% auto no-repeat';
    sample.style.aspectRatio = ratio === "wide" ? "16 / 9" : ratio === "square" ? "1" : "664 / 456";
    figure.append(sample);
  } else {
    image.style.aspectRatio = ratio === "wide" ? "16 / 9" : ratio === "square" ? "1" : "auto";
    figure.append(image);
  }
  if (font === "Inkfree.ttf") caption.style.fontFamily = "Inkfree, var(--sans)";
  figure.append(caption);
  return figure;
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  message(formError);
  const data = new FormData(form);
  const previousCount = previewCount.textContent;
  let status = previousCount;
  try {
    validateStory(data);
    generate.disabled = true;
    generate.textContent = "正在转换…";
    previewCount.textContent = "正在把中文分镜转换为英文提示词…";
    preview.setAttribute("aria-busy", "true");
    const protagonist = parseCharacterDefinition(form.elements.character.value);
    const promptOutput = await postJson("/api/prompts", {
      source_story: sourceStory.value.trim(),
      protagonist,
      scenes: chineseScenes(data.get("story")),
      reference_mode: data.get("mode") === "reference"
    }, "提示词转换服务暂不可用，请检查终端。");
    if (!Array.isArray(promptOutput.scenes) || !promptOutput.character_prompt_en) {
      throw new Error("提示词转换结果不完整。");
    }
    data.set("character", promptOutput.character_prompt_en);
    data.set("story", promptOutput.scenes.map(scene =>
      scene.prompt_en + " # " + scene.caption_zh.replaceAll("#", "＃")
    ).join("\n"));
    generate.textContent = "正在生成…";
    previewCount.textContent = "英文提示词已就绪，正在生成插图…";
    const response = await fetch("/api/generate", { method: "POST", body: data });
    const output = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(typeof output.detail === "string" ? output.detail : "生成服务暂不可用，请检查终端。");
    }
    if (!Array.isArray(output.frames) || !output.frames.length) throw new Error("模型没有返回插图。");
    frames = output.frames;
    resultLayout = data.get("layout");
    resultFont = data.get("font");
    results.dataset.layout = resultLayout;
    results.replaceChildren(...frames.map(frame => frameFigure(frame, resultFont)));
    sampleArt.hidden = sampleCaptions.hidden = true;
    results.hidden = false;
    status = "生成插图 · " + frames.length + " 幅";
    preview.scrollIntoView({ block: "nearest" });
  } catch (error) {
    message(formError, error instanceof TypeError ? "无法连接本地网页服务。请通过终端启动网页后再生成。" : error.message);
  } finally {
    previewCount.textContent = status;
    preview.removeAttribute("aria-busy");
    generate.textContent = "生成插图";
    generate.disabled = false;
  }
});

document.querySelector("#open-export").addEventListener("click", () => {
  message(exportError);
  exportDialog.showModal();
});

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("无法加载导出所需的插图。"));
    image.src = src;
  });
}

function wrapCaption(context, caption, width) {
  const lines = [""];
  for (const character of caption) {
    const index = lines.length - 1;
    if (lines[index] && context.measureText(lines[index] + character).width > width) lines.push(character);
    else lines[index] += character;
  }
  return lines;
}

function drawFrame(context, image, frame, x, y, width, height) {
  context.fillStyle = "#fff";
  context.fillRect(x, y, width, height);
  if (frame.crop) {
    const [zoom, dx, dy] = frame.crop;
    const cropWidth = image.naturalWidth / zoom;
    const cropHeight = cropWidth * height / width;
    const boundedHeight = Math.min(cropHeight, image.naturalHeight);
    const boundedWidth = boundedHeight * width / height;
    context.drawImage(image, (image.naturalWidth - boundedWidth) * dx,
      (image.naturalHeight - boundedHeight) * dy, boundedWidth, boundedHeight, x, y, width, height);
  } else {
    const scale = Math.min(width / image.naturalWidth, height / image.naturalHeight);
    const drawnWidth = image.naturalWidth * scale;
    const drawnHeight = image.naturalHeight * scale;
    context.drawImage(image, x + (width - drawnWidth) / 2, y + (height - drawnHeight) / 2, drawnWidth, drawnHeight);
  }
}

async function exportPng(ratio) {
  const exportFrames = frames;
  const font = resultFont;
  const layout = resultLayout;
  const images = await Promise.all(exportFrames.map(frame => loadImage(frame.src)));
  const canvas = element("canvas", { width: 1040 });
  const context = canvas.getContext("2d");
  if (font === "Inkfree.ttf") await document.fonts.load("22px Inkfree");
  const captionFont = font === "Inkfree.ttf" ? '22px Inkfree, "Microsoft YaHei", sans-serif' : '22px "Microsoft YaHei", sans-serif';
  const columns = layout === "plain" ? 1 : 2;
  const gap = 18;
  const groups = [];
  for (let index = 0; index < exportFrames.length;) {
    const count = index === 0 && layout === "classic" ? 1 : columns;
    groups.push(exportFrames.slice(index, index + count).map((frame, offset) => ({ frame, image: images[index + offset] })));
    index += count;
  }

  context.font = captionFont;
  let height = 90;
  const rows = groups.map((group, index) => {
    const slots = index === 0 && layout === "classic" ? 1 : columns;
    const width = (canvas.width - 48 - gap * (slots - 1)) / slots;
    const cells = group.map(({ frame, image }) => {
      const aspect = ratio === "wide" ? 16 / 9 : ratio === "square" ? 1 :
        frame.crop ? 664 / 456 : image.naturalWidth / image.naturalHeight;
      return { frame, image, lines: wrapCaption(context, frame.caption, width - 16), height: Math.round(width / aspect) };
    });
    const row = { y: height, width, cells };
    height += Math.max(...cells.map(cell => cell.height + cell.lines.length * 31)) + 30;
    return row;
  });
  canvas.height = height;
  context.fillStyle = "#fff8e3";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#252729";
  context.font = 'bold 38px "Microsoft YaHei", sans-serif';
  context.fillText(storyTitle, 24, 56);
  context.font = captionFont;
  for (const row of rows) {
    row.cells.forEach((cell, index) => {
      const x = 24 + index * (row.width + gap);
      drawFrame(context, cell.image, cell.frame, x, row.y, row.width, cell.height);
      cell.lines.forEach((line, lineIndex) => context.fillText(line, x + 8, row.y + cell.height + 28 + lineIndex * 31));
    });
  }

  const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("长图尺寸过大，请减少分镜数量后重试。");
  const url = URL.createObjectURL(blob);
  element("a", { href: url, download: storyTitle + ".png" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

async function exportPdf(ratio) {
  const exportFrames = frames;
  const content = element("div", { className: "results" });
  content.dataset.layout = resultLayout;
  content.append(...exportFrames.map(frame => frameFigure(frame, resultFont, ratio)));
  printStory.replaceChildren(element("h1", { textContent: storyTitle }), content);
  const samplePanels = Array.from(content.querySelectorAll(".sample-print-image"));
  if (samplePanels.length) {
    const image = await loadImage(sampleImage);
    const height = ratio === "wide" ? 374 : ratio === "square" ? 664 : 456;
    samplePanels.forEach((panel, index) => {
      const frame = exportFrames[index];
      const canvas = element("canvas", { width: 664, height });
      drawFrame(canvas.getContext("2d"), image, frame, 0, 0, canvas.width, canvas.height);
      panel.replaceWith(element("img", { src: canvas.toDataURL(), alt: frame.caption }));
    });
  }
  await Promise.all(Array.from(content.querySelectorAll("img"), image => image.decode()));
  exportDialog.close();
  window.print();
}

exportButton.addEventListener("click", async () => {
  message(exportError);
  exportButton.disabled = true;
  try {
    const ratio = document.querySelector("#export-size").value;
    if (document.querySelector("#export-format").value === "png") {
      await exportPng(ratio);
      exportDialog.close();
    } else {
      await exportPdf(ratio);
    }
  } catch (error) {
    message(exportError, error.message);
  } finally {
    exportButton.disabled = false;
  }
});

