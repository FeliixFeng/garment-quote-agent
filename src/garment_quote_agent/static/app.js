const input = document.querySelector('#image');
const fileName = document.querySelector('#file-name');
const form = document.querySelector('.consult-card');
const button = document.querySelector('.submit');

input?.addEventListener('change', () => {
  const file = input.files?.[0];
  if (!file) {
    fileName.textContent = '支持 PNG / JPG / WEBP，单张不超过 8 MB';
    return;
  }
  fileName.textContent = `${file.name} · ${(file.size / 1024 / 1024).toFixed(2)} MB`;
});

form?.addEventListener('submit', () => {
  button.disabled = true;
  button.querySelector('span:first-child').textContent = '正在读取图片与整理资料…';
  if (!document.querySelector('#loading')) {
    const loading = document.createElement('div');
    loading.id = 'loading';
    loading.className = 'loading-note';
    loading.textContent = '正在调用多模态顾问和本地知识库，请稍候。';
    button.insertAdjacentElement('afterend', loading);
  }
});
