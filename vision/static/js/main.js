// Setup Chart.js
const ctx = document.getElementById('trafficChart').getContext('2d');

Chart.defaults.color = '#94a3b8';
Chart.defaults.font.family = "'Inter', sans-serif";

const trafficChart = new Chart(ctx, {
    type: 'bar',
    data: {
        labels: ['Lane 1', 'Lane 2', 'Lane 3', 'Lane 4'],
        datasets: [{
            label: 'Vehicles Detected',
            data: [0, 0, 0, 0],
            backgroundColor: 'rgba(59, 130, 246, 0.6)',
            borderColor: 'rgba(59, 130, 246, 1)',
            borderWidth: 1,
            borderRadius: 4
        }]
    },
    options: {
        responsive: true,
        scales: {
            y: {
                beginAtZero: true,
                grid: {
                    color: '#334155'
                }
            },
            x: {
                grid: {
                    display: false
                }
            }
        },
        plugins: {
            legend: {
                display: false
            }
        },
        animation: {
            duration: 0 // Disable animation for real-time updates
        }
    }
});

// Setup Server-Sent Events to receive data
const eventSource = new EventSource('/data');
const lanesContainer = document.getElementById('lanes-container');
const alertBanner = document.getElementById('ambulance-alert');

eventSource.onmessage = function (event) {
    const data = JSON.parse(event.data);
    updateDashboard(data);
};

function updateDashboard(data) {
    let hasAmbulance = false;
    let newChartData = [];

    // Update real metrics
    if (data.fps !== undefined) {
        document.getElementById('fps-val').innerText = data.fps;
    }
    if (data.pixels_per_sec !== undefined) {
        document.getElementById('pixels-val').innerText = data.pixels_per_sec.toLocaleString();
    }

    // Clear current lanes HTML
    lanesContainer.innerHTML = '';

    data.lanes.forEach(lane => {
        // Update Chart Data
        newChartData.push(lane.count);

        // Check for global ambulance status
        if (lane.has_ambulance) {
            hasAmbulance = true;
        }

        // Build Lane Cards
        const lightClass = lane.green ? 'green' : 'red';
        const cardHTML = `
            <div class="lane-card ${lane.has_ambulance ? 'border-red' : ''}">
                <h3>Lane ${lane.id}</h3>
                <div class="light-box ${lightClass}"></div>
                <div class="vehicle-count">${lane.count} vehicles</div>
                ${lane.has_ambulance ? '<div style="color:var(--red-light); margin-top:5px; font-weight:bold;">🚑 AMBULANCE</div>' : ''}
            </div>
        `;
        lanesContainer.innerHTML += cardHTML;
    });

    // Update Chart
    trafficChart.data.datasets[0].data = newChartData;
    trafficChart.update();

    // Toggle Alert Banner
    if (hasAmbulance) {
        alertBanner.classList.remove('hidden');
    } else {
        alertBanner.classList.add('hidden');
    }
}

// Setup Video Controls
const uploadInput = document.getElementById('video-upload');
const webcamBtn = document.getElementById('webcam-btn');
const videoImg = document.querySelector('.video-container img');

uploadInput.addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('video', file);

    const label = uploadInput.previousElementSibling;
    const originalText = label.innerText;
    label.innerText = "Uploading...";
    webcamBtn.disabled = true;

    try {
        const response = await fetch('/upload_video', {
            method: 'POST',
            body: formData
        });
        if (response.ok) {
            // Force browser to reload the MJPEG stream
            videoImg.src = '/video_feed?' + new Date().getTime();
        } else {
            alert('Video upload failed.');
        }
    } catch (err) {
        console.error('Upload error:', err);
    } finally {
        label.innerText = originalText;
        webcamBtn.disabled = false;
        uploadInput.value = ''; // Reset input
    }
});

webcamBtn.addEventListener('click', async () => {
    webcamBtn.disabled = true;
    const originalText = webcamBtn.innerText;
    webcamBtn.innerText = "Switching...";

    try {
        const response = await fetch('/set_webcam', { method: 'POST' });
        if (response.ok) {
            // Force browser to reload the MJPEG stream
            videoImg.src = '/video_feed?' + new Date().getTime();
        } else {
            alert('Failed to switch to webcam.');
        }
    } catch (err) {
        console.error('Webcam switch error:', err);
    } finally {
        webcamBtn.innerText = originalText;
        webcamBtn.disabled = false;
    }
});
