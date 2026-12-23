function hideBrokenArtwork(image) {
    if (image.matches(".artwork img, .hero-backdrop")) {
        image.hidden = true;
    }
}

document.addEventListener("error", (event) => {
    if (event.target instanceof HTMLImageElement) {
        hideBrokenArtwork(event.target);
    }
}, true);

document.querySelectorAll("img").forEach((image) => {
    if (image.complete && !image.naturalWidth) {
        hideBrokenArtwork(image);
    }
});
