(function () {
    'use strict';

    const faceMethodSelect = document.getElementById("faceMethod");
    const uploadSection = document.getElementById("uploadSection");
    const webcamSection = document.getElementById("webcamSection");
    const video = document.getElementById("video");
    const canvas = document.getElementById("canvas");
    const ctx = canvas?.getContext("2d");
    const messageElem = document.getElementById("message");
    const captureButton = document.getElementById("capture");
    const capturedImageInput = document.getElementById("capturedImage");
    const preview = document.getElementById("capturedPreview");
    const retakeBtn = document.getElementById("retake");
    let webcamStream = null;
    let detectionInterval = null;

    if (faceMethodSelect) {
        faceMethodSelect.addEventListener("change", () => {
            if (faceMethodSelect.value === "webcam") {
                uploadSection.style.display = "none";
                webcamSection.style.display = "block";
                startWebcam();
            } else {
                uploadSection.style.display = "block";
                webcamSection.style.display = "none";
                stopWebcam();
            }
        });
    }

    function startWebcam() {
        navigator.mediaDevices.getUserMedia({ video: true })
            .then(stream => {
                webcamStream = stream;
                video.srcObject = stream;
                video.play();
                detectFace();
            })
            .catch(err => console.error("Webcam Error: ", err));
    }

    function stopWebcam() {
        if (webcamStream) {
            webcamStream.getTracks().forEach(track => track.stop());
            video.srcObject = null;
        }
        clearInterval(detectionInterval);
        detectionInterval = null;
        captureButton.disabled = true;
        messageElem.innerHTML = "";
        ctx?.clearRect(0, 0, canvas.width, canvas.height);
    }

    function detectFace() {
        detectionInterval = setInterval(() => {
            if (faceMethodSelect.value !== "webcam") {
                clearInterval(detectionInterval);
                detectionInterval = null;
                return;
            }

            if (video.readyState === video.HAVE_ENOUGH_DATA) {
                canvas.width = video.videoWidth;
                canvas.height = video.videoHeight;
                ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
                const frame = canvas.toDataURL("image/jpeg");

                fetch("/detect-webcam-face/", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ image: frame }),
                })
                .then(res => res.json())
                .then(data => {
                    messageElem.innerHTML = data.message || "";
                    captureButton.disabled = !data.is_capture_enabled;
                    ctx.clearRect(0, 0, canvas.width, canvas.height);

                    (data.face_boxes || []).forEach(({ x, y, w, h, confidence }) => {
                        ctx.beginPath();
                        ctx.rect(x, y, w, h);
                        ctx.lineWidth = 2;
                        ctx.strokeStyle = "green";
                        ctx.stroke();
                        if (confidence) {
                            ctx.fillStyle = "green";
                            ctx.font = "12px Arial";
                            ctx.fillText(`Confidence: ${(confidence * 100).toFixed(2)}%`, x, y - 5);
                        }
                    });
                })
                .catch(err => console.error("Detection Error:", err));
            }
        }, 1000);
    }

    if (captureButton) {
        captureButton.addEventListener("click", () => {
            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            const imageData = canvas.toDataURL("image/jpeg");
            capturedImageInput.value = imageData;

            preview.src = imageData;
            preview.style.display = "block";
            retakeBtn.style.display = "inline-block";

            alert("Image captured successfully!");
        });
    }

    window.retakeImage = function () {
        capturedImageInput.value = "";
        preview.style.display = "none";
        retakeBtn.style.display = "none";
        messageElem.innerHTML = "";
        captureButton.disabled = false;
    };

    const form = document.querySelector("#memberForm") || document.querySelector("#adminForm");
    if (form) {
        form.addEventListener("submit", function (e) {
            const method = faceMethodSelect?.value;
            const fileInput = document.querySelector('input[name="face_image"]');
            const hasCapture = capturedImageInput?.value.trim() !== "";

            if (method === "upload" && (!fileInput || fileInput.files.length === 0)) {
                alert("Please upload a picture.");
                e.preventDefault();
            } else if (method === "webcam" && !hasCapture) {
                alert("Please capture an image using the webcam.");
                e.preventDefault();
            }
        });
    }

    // Bootstrap validation
    const forms = document.querySelectorAll('.needs-validation');
    Array.from(forms).forEach(form => {
        form.addEventListener('submit', event => {
            if (!form.checkValidity()) {
                event.preventDefault();
                event.stopPropagation();
            }
            form.classList.add('was-validated');
        }, false);
    });
})();
