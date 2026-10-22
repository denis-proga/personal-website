// Счётчик знаков под полями «короткое описание» (по одному на язык)
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('textarea[id^="id_short_description"]').forEach(function (area) {
    var max = parseInt(area.getAttribute('maxlength'), 10) || 200;
    var note = document.createElement('div');
    note.style.cssText = 'margin-top:4px;font-size:12px;color:#666';
    area.insertAdjacentElement('afterend', note);
    var update = function () {
      var n = area.value.length;
      note.textContent = n + ' / ' + max;
      note.style.color = n > max * 0.9 ? '#b00020' : '#666';
    };
    area.addEventListener('input', update);
    update();
  });
});
