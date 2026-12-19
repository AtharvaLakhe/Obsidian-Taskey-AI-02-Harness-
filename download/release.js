fetch('/latest.json', { cache: 'no-store' })
  .then((r) => r.json())
  .then((release) => {
    if (!/^\d+\.\d+\.\d+$/.test(release.version)) return
    document.querySelector('#download').href = '/Taskey-' + release.version + '-Setup.exe'
    document.querySelector('#build').textContent =
      'v' + release.version + ' · ' + (release.size / 1048576).toFixed(1) + ' MB'
    document.querySelector('#hash').textContent = release.sha256
  })
  .catch(() => {
    document.querySelector('#hash').textContent = 'Unable to load the release checksum.'
  })
