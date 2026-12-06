/* Behaviour of the criteria tree (port of AdvancedSearchDialog's tree logic). */
(function () {
  "use strict";
  var form = document.getElementById("adv");
  var tree = document.getElementById("tree");

  // Unchecking a node unchecks its descendants; checking a node expands it.
  tree.addEventListener("change", function (ev) {
    var cb = ev.target;
    if (cb.type !== "checkbox") return;
    var li = cb.closest("li");
    var details = li && li.querySelector(":scope > details");
    if (!cb.checked && li) {
      li.querySelectorAll("input[type=checkbox]").forEach(function (c) { c.checked = false; });
    }
    if (cb.checked && details) details.open = true;
    updateMarks();
  });

  // mark groups that contain a selection
  function updateMarks() {
    tree.querySelectorAll("details").forEach(function (d) {
      var any = d.querySelector("input[type=checkbox]:checked");
      d.classList.toggle("has-sel", !!any);
    });
  }

  document.getElementById("reset").addEventListener("click", function () {
    setTimeout(function () {
      tree.querySelectorAll("details").forEach(function (d) { d.open = false; });
      updateMarks();
    }, 0);
  });

  // Do not search with nothing entered.
  form.addEventListener("submit", function (ev) {
    var phrase = form.elements.phrase.value.trim();
    var any = tree.querySelector("input[type=checkbox]:checked");
    if (!phrase && !any) ev.preventDefault();
  });
})();
