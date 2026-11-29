'use strict';
// The site owns consent and signaling. Never dismiss a screen-sharing prompt or
// claim native access is active: the user must explicitly enable an authorized
// browser capture or configure the optional native host in trusted chrome.
(()=>{document.documentElement.dataset.confluenceBrowserAccessExtension='2';})();
