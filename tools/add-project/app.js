const form = document.querySelector('#project-form');
const token = document.querySelector('[name=portfolio-token]').content;
const status = document.querySelector('#status');
const quit = document.querySelector('#quit');
const openFolder = document.querySelector('#open-folder');
const previewImage = document.querySelector('#preview-image');
const previewEmpty = document.querySelector('#preview-empty');
const fields = ['title', 'caption', 'overview', 'notes', 'alt'];
const byName = (name) => form.elements.namedItem(name);
let render = null;
let previewUrl = '';
let savedSlug = '';

function announce(message, error = false) {
    status.textContent = message;
    status.classList.toggle('error', error);
}

function showPreview(blob) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = blob ? URL.createObjectURL(blob) : '';
    if (blob) previewImage.src = previewUrl;
    else previewImage.removeAttribute('src');
    previewImage.hidden = !blob;
    previewEmpty.hidden = Boolean(blob);
}

function jpeg(image, width, height, quality, background = '#fff') {
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d');
    const scale = Math.min(width / image.naturalWidth, height / image.naturalHeight);
    const drawnWidth = image.naturalWidth * scale;
    const drawnHeight = image.naturalHeight * scale;
    context.fillStyle = background;
    context.fillRect(0, 0, width, height);
    context.imageSmoothingQuality = 'high';
    context.drawImage(image, (width - drawnWidth) / 2, (height - drawnHeight) / 2, drawnWidth, drawnHeight);
    return new Promise((resolve, reject) => {
        canvas.toBlob((blob) => {
            if (blob) resolve(blob);
            else reject(new Error('The render could not be converted. Try a smaller image.'));
        }, 'image/jpeg', quality);
    });
}

async function prepareRender(file) {
    if (!/\.(jpe?g|png|webp)$/i.test(file.name)) {
        throw new Error('Choose a JPEG, PNG, or WebP render.');
    }
    const url = URL.createObjectURL(file);
    const image = new Image();
    try {
        image.src = url;
        await image.decode();
        if (!image.naturalWidth || !image.naturalHeight || image.naturalWidth * image.naturalHeight > 40_000_000) {
            throw new Error('Choose a render under 40 megapixels.');
        }
        const scale = Math.min(1, 1200 / Math.max(image.naturalWidth, image.naturalHeight));
        const cover = await jpeg(image, image.naturalWidth, image.naturalHeight, 0.94);
        const thumbnail = await jpeg(image, 640, 400, 0.88, '#fafafa');
        const preview = await jpeg(image, Math.max(1, Math.round(image.naturalWidth * scale)),
            Math.max(1, Math.round(image.naturalHeight * scale)), 0.87);
        return {cover, thumbnail, preview};
    } finally {
        URL.revokeObjectURL(url);
    }
}

async function post(path, files = {}, key = '') {
    // Keep the CAD exports as binary blobs so the local server can stream them straight to disk.
    const project = Object.fromEntries(fields.map((name) => [name, byName(name).value.trim()]));
    const sizes = Object.fromEntries(Object.entries(files).map(([name, file]) => [name, file.size]));
    const header = JSON.stringify({project, sizes, key}) + '\n';
    const response = await fetch(path, {
        method: 'POST',
        headers: {'Content-Type': 'application/octet-stream', 'X-Portfolio-Token': token},
        body: new Blob([header, ...Object.values(files)]),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    return result;
}

async function run(message, operation) {
    const controls = [...form.elements, quit];
    controls.forEach((control) => { control.disabled = true; });
    announce(message);
    try {
        await operation();
    } catch (error) {
        announce(error.message || 'Something went wrong. Try again.', true);
    } finally {
        controls.forEach((control) => { control.disabled = false; });
    }
}

byName('render').addEventListener('change', () => {
    const file = byName('render').files[0];
    render = null;
    showPreview(null);
    if (!file) return;
    run('Preparing the render…', async () => {
        try {
            render = await prepareRender(file);
        } catch (error) {
            byName('render').value = '';
            if (error instanceof DOMException) throw new Error('The selected render could not be opened.');
            throw error;
        }
        showPreview(render.thumbnail);
        announce('Render ready.');
    });
});

document.querySelector('#generate').addEventListener('click', () => {
    const key = byName('key').value.trim();
    if (!byName('title').value.trim() || !render || !key) {
        announce('Enter a project name and Gemini API key, and choose a render.', true);
        return;
    }
    run('Drafting with Gemini…', async () => {
        const {draft} = await post('/draft', {preview: render.preview}, key);
        for (const name of fields.slice(1)) byName(name).value = draft[name].slice(0, byName(name).maxLength);
        announce('Draft ready. Review the text before adding the project.');
    });
});

form.addEventListener('submit', (event) => {
    event.preventDefault();
    const step = byName('step').files[0];
    const stl = byName('stl').files[0];
    if (!render || !/\.st(e)?p$/i.test(step?.name || '') || !/\.stl$/i.test(stl?.name || '')) {
        announce('Choose a STEP export, an STL export, and a render.', true);
        return;
    }
    if (Math.max(step.size, stl.size) > 100 * 1024 * 1024) {
        announce('Each CAD export must be 100 MiB or smaller.', true);
        return;
    }
    run('Saving to the portfolio…', async () => {
        const {folder} = await post('/save', {step, stl, cover: render.cover, thumbnail: render.thumbnail});
        const key = byName('key').value;
        form.reset();
        byName('key').value = key;
        render = null;
        showPreview(null);
        savedSlug = folder.split('/').at(-1);
        openFolder.hidden = false;
        announce(`Added to ${folder}.`);
    });
});

openFolder.addEventListener('click', async () => {
    try {
        await post(`/open-folder/${encodeURIComponent(savedSlug)}`);
    } catch (error) {
        announce(error.message, true);
    }
});

quit.addEventListener('click', async () => {
    const dirty = fields.some((name) => byName(name).value.trim()) || byName('step').files.length
        || byName('stl').files.length || byName('render').files.length;
    if (dirty && !window.confirm('Close the app and discard the current form?')) return;
    try {
        await post('/quit');
        form.reset();
        form.hidden = true;
        quit.hidden = true;
        document.querySelector('h1').textContent = 'App closed';
    } catch {
        announce('The app is unavailable. You can close this tab.', true);
    }
});
