// Crop and draw on a screenshot before sending it: pen, arrow, box, text and opaque patches.
const LoroImageEditor = (() => {
  const TOOLS = [['crop', 'crop', 'Crop'], ['pen', 'edit', 'Pen'], ['arrow', 'north_east', 'Arrow'], ['box', 'crop_square', 'Box'], ['text', 'title', 'Text'], ['hide', 'visibility_off', 'Hide an area']];
  const COLOURS = ['#ef4444', '#facc15', '#22c55e', '#3b82f6', '#ffffff', '#000000'];
  const LONGEST = 4096;

  function drawMark(context, mark, size) {
    context.strokeStyle = context.fillStyle = mark.colour;
    context.lineWidth = size;
    context.lineCap = context.lineJoin = 'round';
    const [start, end] = [mark.points[0], mark.points[mark.points.length - 1]];
    const box = [Math.min(start[0], end[0]), Math.min(start[1], end[1]), Math.abs(end[0] - start[0]), Math.abs(end[1] - start[1])];
    if (mark.tool === 'pen') {
      context.beginPath();
      mark.points.forEach(([x, y], index) => (index ? context.lineTo(x, y) : context.moveTo(x, y)));
      context.stroke();
    } else if (mark.tool === 'box') context.strokeRect(...box);
    // Opaque, never blurred: a blur can be undone.
    else if (mark.tool === 'hide') { context.fillStyle = '#000000'; context.fillRect(...box); }
    else if (mark.tool === 'text') {
      context.font = `600 ${size * 6}px sans-serif`;
      context.fillText(mark.text, ...start);
    } else if (mark.tool === 'arrow') {
      const angle = Math.atan2(end[1] - start[1], end[0] - start[0]);
      context.beginPath();
      context.moveTo(...start);
      context.lineTo(...end);
      for (const side of [-1, 1]) {
        context.moveTo(...end);
        context.lineTo(end[0] - size * 5 * Math.cos(angle + side * 0.5), end[1] - size * 5 * Math.sin(angle + side * 0.5));
      }
      context.stroke();
    }
  }

  // Resolves with the edited image as a PNG blob, or null when cancelled.
  function open(url) {
    return new Promise((resolve) => {
      const image = new Image();
      image.onerror = () => resolve(null);
      image.onload = () => build(image, resolve);
      image.src = url;
    });
  }

  function build(image, resolve) {
    const scale = Math.min(1, LONGEST / Math.max(image.naturalWidth, image.naturalHeight));
    const width = Math.round(image.naturalWidth * scale);
    const height = Math.round(image.naturalHeight * scale);
    const size = Math.max(3, Math.round(Math.max(width, height) / 300));
    const marks = [];
    let crop = null;
    const done = []; // what was drawn or cropped, in order: undo walks it back, redo forward
    const undone = [];
    const record = (entry) => { done.push(entry); undone.length = 0; };
    let tool = 'pen';
    let colour = COLOURS[0];
    let drawing = null;
    let result = null;
    const { dialog, heading, box: dialogBox } = LoroDialog.create(LoroI18n.t('Edit image'), 'preview');
    const button = (attrs, icon, label) => `<button type="button" class="btn btn-ghost btn-sm btn-square" ${attrs} title="${LoroI18n.t(label)}" aria-label="${LoroI18n.t(label)}"><span class="material-symbols-outlined" aria-hidden="true">${icon}</span></button>`;
    dialogBox.innerHTML = `<div class="flex flex-col gap-2 h-full">
      <div class="flex flex-wrap items-center gap-1" data-bar>
        ${TOOLS.map(([id, icon, label]) => button(`data-tool="${id}" aria-pressed="${id === tool}"`, icon, label)).join('')}
        ${COLOURS.map(value => `<button type="button" data-colour="${value}" aria-label="${value}" aria-pressed="${value === colour}" class="btn btn-outline btn-square btn-sm" style="background:${value}"></button>`).join('')}
        ${button('data-undo', 'undo', 'Undo')}
        ${button('data-redo', 'redo', 'Redo')}
        <button type="button" class="btn btn-sm ml-auto" data-cancel>${LoroI18n.t('Cancel')}</button>
        <button type="button" class="btn btn-sm btn-primary" data-done>${LoroI18n.t('Done')}</button>
      </div>
      <div class="flex-1 min-h-0 flex items-center justify-center overflow-hidden">
        <canvas class="max-w-full max-h-full touch-none cursor-crosshair rounded-lg" width="${width}" height="${height}"></canvas>
      </div>
    </div>`;
    dialog.querySelector('[data-bar]').prepend(heading);
    const canvas = dialog.querySelector('canvas');
    const context = canvas.getContext('2d');

    function paint(target = context, shade = true) {
      target.drawImage(image, 0, 0, width, height);
      for (const mark of drawing && drawing.tool !== 'crop' ? [...marks, drawing] : marks) drawMark(target, mark, size);
      const area = drawing?.tool === 'crop' ? box(drawing) : crop;
      if (!shade || !area) return;
      target.fillStyle = 'rgba(0,0,0,0.55)';
      const path = new Path2D();
      path.rect(0, 0, width, height);
      path.rect(...area);
      target.fill(path, 'evenodd');
    }

    const box = (mark) => {
      const [a, b] = [mark.points[0], mark.points[mark.points.length - 1]];
      return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1])];
    };
    const point = (event) => {
      const bounds = canvas.getBoundingClientRect();
      return [Math.max(0, Math.min(width, (event.clientX - bounds.left) * width / bounds.width)),
        Math.max(0, Math.min(height, (event.clientY - bounds.top) * height / bounds.height))];
    };

    canvas.addEventListener('pointerdown', async (event) => {
      const start = point(event);
      if (tool === 'text') {
        const text = await LoroDialog.ask({ title: LoroI18n.t('Text'), label: LoroI18n.t('Text to write on the image'), ok: LoroI18n.t('Add') });
        if (text) { const mark = { tool, colour, points: [start], text }; marks.push(mark); record({ mark }); }
        paint();
        return;
      }
      canvas.setPointerCapture(event.pointerId);
      drawing = { tool, colour, points: [start] };
    });
    canvas.addEventListener('pointermove', (event) => {
      if (!drawing) return;
      drawing.points.push(point(event));
      paint();
    });
    canvas.addEventListener('pointerup', () => {
      if (!drawing) return;
      if (drawing.tool === 'crop') {
        const area = box(drawing);
        const before = crop;
        crop = area[2] > 8 && area[3] > 8 ? area : null;
        if (crop !== before) record({ before, after: crop });
      } else if (drawing.points.length > 1) { marks.push(drawing); record({ mark: drawing }); }
      drawing = null;
      paint();
    });

    function undo() {
      const entry = done.pop();
      if (!entry) return;
      if (entry.mark) marks.splice(marks.indexOf(entry.mark), 1);
      else crop = entry.before;
      undone.push(entry);
      paint();
    }
    function redo() {
      const entry = undone.pop();
      if (!entry) return;
      if (entry.mark) marks.push(entry.mark);
      else crop = entry.after;
      done.push(entry);
      paint();
    }
    dialog.addEventListener('keydown', (event) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === 'z') { event.preventDefault(); (event.shiftKey ? redo : undo)(); }
      else if (key === 'y') { event.preventDefault(); redo(); }
    });
    dialog.addEventListener('click', (event) => {
      const target = event.target.closest('[data-tool], [data-colour], [data-undo], [data-redo], [data-cancel], [data-done]');
      if (!target) return;
      if (target.dataset.tool) {
        tool = target.dataset.tool;
        dialog.querySelectorAll('[data-tool]').forEach(item => item.setAttribute('aria-pressed', String(item === target)));
      } else if (target.dataset.colour) {
        colour = target.dataset.colour;
        dialog.querySelectorAll('[data-colour]').forEach(item => item.setAttribute('aria-pressed', String(item === target)));
      } else if (target.hasAttribute('data-undo')) undo();
      else if (target.hasAttribute('data-redo')) redo();
      else if (target.hasAttribute('data-cancel')) dialog.close();
      else {
        const full = Object.assign(document.createElement('canvas'), { width, height });
        paint(full.getContext('2d'), false);
        const [x, y, w, h] = (crop || [0, 0, width, height]).map(Math.round);
        const out = Object.assign(document.createElement('canvas'), { width: w, height: h });
        out.getContext('2d').drawImage(full, x, y, w, h, 0, 0, w, h);
        out.toBlob((blob) => { result = blob; dialog.close(); }, 'image/png');
      }
    });
    document.body.append(dialog);
    dialog.addEventListener('close', () => { dialog.remove(); resolve(result); }, { once: true });
    dialog.showModal();
    paint();
  }

  // Lets the user look at the chosen pictures, edit or drop some, then attach them.
  // Resolves with the files to attach, or null when cancelled.
  function review(files) {
    return new Promise((resolve) => {
      const items = files.map(file => ({ file, url: URL.createObjectURL(file) }));
      let current = 0;
      let result = null;
      const { dialog, heading, box } = LoroDialog.create(LoroI18n.t('Review images'), 'preview');
      box.innerHTML = `<div class="flex flex-col gap-3 h-full">
        <div class="flex flex-wrap items-center gap-2" data-bar>
          <button type="button" class="btn btn-sm ml-auto" data-edit>${LoroI18n.t('Edit image')}</button>
          <button type="button" class="btn btn-sm" data-cancel>${LoroI18n.t('Cancel')}</button>
          <button type="button" class="btn btn-sm btn-primary" data-attach></button>
        </div>
        <div class="flex-1 min-h-0 flex items-center justify-center overflow-hidden"><img data-main alt="" class="max-w-full max-h-full rounded-lg object-contain"></div>
        <div class="flex gap-2 overflow-x-auto py-1" data-strip></div>
      </div>`;
      dialog.querySelector('[data-bar]').prepend(heading);
      const main = dialog.querySelector('[data-main]');
      const strip = dialog.querySelector('[data-strip]');
      const attach = dialog.querySelector('[data-attach]');

      function draw() {
        if (!items.length) { dialog.close(); return; }
        current = Math.min(current, items.length - 1);
        main.src = items[current].url;
        attach.textContent = `${LoroI18n.t('Attach')} (${items.length})`;
        strip.innerHTML = items.map((item, i) => `<div class="relative shrink-0">
          <button type="button" data-pick="${i}" aria-label="${LoroI18n.t('Image')} ${i + 1}" class="block w-16 h-16 rounded-md overflow-hidden border-2 ${i === current ? 'border-primary' : 'border-outline-variant'}"><img src="${item.url}" alt="" class="w-full h-full object-cover"></button>
          <button type="button" data-drop="${i}" aria-label="${LoroI18n.t('Remove')}" title="${LoroI18n.t('Remove')}" class="btn btn-outline btn-sm absolute -top-1 -right-1 w-5 h-5 flex"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">close</span></button>
        </div>`).join('');
      }

      dialog.addEventListener('click', async (event) => {
        const target = event.target.closest('[data-pick], [data-drop], [data-edit], [data-cancel], [data-attach]');
        if (!target) return;
        if (target.dataset.pick !== undefined) { current = Number(target.dataset.pick); draw(); }
        else if (target.dataset.drop !== undefined) {
          const [gone] = items.splice(Number(target.dataset.drop), 1);
          URL.revokeObjectURL(gone.url);
          draw();
        } else if (target.hasAttribute('data-edit')) {
          const item = items[current];
          const blob = await open(item.url);
          if (!blob) return;
          const name = item.file.name.replace(/\.[^.]+$/, '') + '.png';
          URL.revokeObjectURL(item.url);
          item.file = new File([blob], name, { type: 'image/png' });
          item.url = URL.createObjectURL(item.file);
          draw();
        } else if (target.hasAttribute('data-cancel')) dialog.close();
        else { result = items.map(item => item.file); dialog.close(); }
      });
      document.body.append(dialog);
      dialog.addEventListener('close', () => {
        items.forEach(item => URL.revokeObjectURL(item.url));
        dialog.remove();
        resolve(result);
      }, { once: true });
      dialog.showModal();
      draw();
    });
  }

  return { open, review };
})();
