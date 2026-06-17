/**
 * Charting configurations and helpers using Chart.js.
 * Wraps charts with custom glowing themes and cleans up old instances to avoid canvas reuse errors.
 */

// Keep track of active chart instances
const chartInstances = {};

function destroyChart(id) {
  if (chartInstances[id]) {
    chartInstances[id].destroy();
    delete chartInstances[id];
  }
}

/**
 * Creates/Updates the LSTM stock price forecast chart.
 */
function renderForecastChart(canvasId, dates, prices, forecastDates, forecastPrices) {
  destroyChart(canvasId);
  
  const ctx = document.getElementById(canvasId).getContext('2d');
  
  // Create gradient fills
  const priceGradient = ctx.createLinearGradient(0, 0, 0, 300);
  priceGradient.addColorStop(0, 'rgba(0, 229, 255, 0.2)');
  priceGradient.addColorStop(1, 'rgba(0, 229, 255, 0.0)');

  const forecastGradient = ctx.createLinearGradient(0, 0, 0, 300);
  forecastGradient.addColorStop(0, 'rgba(162, 0, 255, 0.2)');
  forecastGradient.addColorStop(1, 'rgba(162, 0, 255, 0.0)');

  const allLabels = [...dates, ...forecastDates];
  
  // Align pricing datasets (historical vs forecasted overlay)
  const historicalData = [...prices];
  const forecastData = Array(prices.length - 1).fill(null);
  if (prices.length > 0) {
    forecastData.push(prices[prices.length - 1]); // Connect forecast line to historical price
  }
  forecastData.push(...forecastPrices);

  chartInstances[canvasId] = new Chart(ctx, {
    type: 'line',
    data: {
      labels: allLabels,
      datasets: [
        {
          label: 'Historical Price',
          data: historicalData,
          borderColor: '#00e5ff',
          borderWidth: 2,
          pointRadius: 0,
          backgroundColor: priceGradient,
          fill: true,
          tension: 0.1
        },
        {
          label: 'LSTM Forecast',
          data: forecastData,
          borderColor: '#a200ff',
          borderWidth: 2,
          borderDash: [5, 5],
          pointRadius: 2,
          pointBackgroundColor: '#a200ff',
          backgroundColor: forecastGradient,
          fill: true,
          tension: 0.1
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          labels: { color: '#e0e0e0', font: { family: 'Outfit' } }
        },
        tooltip: {
          mode: 'index',
          intersect: false
        }
      },
      scales: {
        x: {
          grid: { color: 'rgba(255, 255, 255, 0.04)' },
          ticks: { color: '#a0a0a0', maxTicksLimit: 8, font: { family: 'Outfit' } }
        },
        y: {
          grid: { color: 'rgba(255, 255, 255, 0.04)' },
          ticks: { color: '#a0a0a0', font: { family: 'Outfit' } }
        }
      }
    }
  });
}

/**
 * Renders SHAP feature importance charts.
 */
function renderSHAPChart(canvasId, labels, values) {
  destroyChart(canvasId);
  
  const ctx = document.getElementById(canvasId).getContext('2d');
  
  // Set custom green/red bar colors based on positive/negative impact
  const backgroundColors = values.map(v => v >= 0 ? 'rgba(0, 255, 102, 0.45)' : 'rgba(255, 59, 48, 0.45)');
  const borderColors = values.map(v => v >= 0 ? '#00ff66' : '#ff3b30');

  chartInstances[canvasId] = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: labels,
      datasets: [{
        label: 'SHAP Contribution Value (Impact on Risk)',
        data: values,
        backgroundColor: backgroundColors,
        borderColor: borderColors,
        borderWidth: 1.5,
        borderRadius: 4
      }]
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: function(context) {
              const val = context.raw;
              return `${val >= 0 ? '+' : ''}${val.toFixed(4)} (Risk ${val >= 0 ? 'Increase' : 'Decrease'})`;
            }
          }
        }
      },
      scales: {
        x: {
          grid: { color: 'rgba(255, 255, 255, 0.04)' },
          ticks: { color: '#a0a0a0', font: { family: 'Outfit' } }
        },
        y: {
          grid: { display: false },
          ticks: { color: '#ffffff', font: { family: 'Outfit', size: 11 } }
        }
      }
    }
  });
}

/**
 * Renders Backtest Equity Curve.
 */
function renderEquityChart(canvasId, dates, values) {
  destroyChart(canvasId);
  
  const ctx = document.getElementById(canvasId).getContext('2d');
  const gradient = ctx.createLinearGradient(0, 0, 0, 300);
  gradient.addColorStop(0, 'rgba(0, 255, 102, 0.15)');
  gradient.addColorStop(1, 'rgba(0, 255, 102, 0.0)');

  chartInstances[canvasId] = new Chart(ctx, {
    type: 'line',
    data: {
      labels: dates,
      datasets: [{
        label: 'Account Equity ($)',
        data: values,
        borderColor: '#00ff66',
        borderWidth: 2,
        pointRadius: 0,
        backgroundColor: gradient,
        fill: true,
        tension: 0.1
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false }
      },
      scales: {
        x: {
          grid: { color: 'rgba(255, 255, 255, 0.04)' },
          ticks: { color: '#a0a0a0', maxTicksLimit: 12, font: { family: 'Outfit' } }
        },
        y: {
          grid: { color: 'rgba(255, 255, 255, 0.04)' },
          ticks: { color: '#a0a0a0', font: { family: 'Outfit' } }
        }
      }
    }
  });
}

/**
 * Analytics page latency comparison chart.
 */
function renderLatencyChart(canvasId, labels, values) {
  destroyChart(canvasId);
  
  const ctx = document.getElementById(canvasId).getContext('2d');
  
  chartInstances[canvasId] = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: labels,
      datasets: [{
        label: 'Latency (ms)',
        data: values,
        backgroundColor: 'rgba(0, 229, 255, 0.35)',
        borderColor: '#00e5ff',
        borderWidth: 1.5,
        borderRadius: 4
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: '#a0a0a0', font: { family: 'Outfit' } }
        },
        y: {
          grid: { color: 'rgba(255, 255, 255, 0.04)' },
          ticks: { color: '#a0a0a0', font: { family: 'Outfit' } }
        }
      }
    }
  });
}

/**
 * Analytics page cache hit/miss ratio doughnut.
 */
function renderCacheDoughnut(canvasId, hits, misses) {
  destroyChart(canvasId);
  
  const ctx = document.getElementById(canvasId).getContext('2d');
  
  chartInstances[canvasId] = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: ['Cache Hits', 'Cache Misses'],
      datasets: [{
        data: [hits, misses],
        backgroundColor: ['rgba(0, 255, 102, 0.4)', 'rgba(255, 59, 48, 0.4)'],
        borderColor: ['#00ff66', '#ff3b30'],
        borderWidth: 1.5
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'right',
          labels: { color: '#e0e0e0', font: { family: 'Outfit' } }
        }
      }
    }
  });
}

/**
 * Renders portfolio weight allocation doughnut.
 */
function renderAllocationChart(canvasId, labels, values) {
  destroyChart(canvasId);
  
  const ctx = document.getElementById(canvasId).getContext('2d');
  
  const colors = [
    'rgba(0, 229, 255, 0.45)',
    'rgba(0, 255, 102, 0.45)',
    'rgba(162, 0, 255, 0.45)',
    'rgba(255, 170, 0, 0.45)',
    'rgba(255, 59, 48, 0.45)',
    'rgba(240, 240, 240, 0.45)'
  ];
  const borderColors = [
    '#00e5ff',
    '#00ff66',
    '#a200ff',
    '#ffaa00',
    '#ff3b30',
    '#f0f0f0'
  ];

  chartInstances[canvasId] = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: labels,
      datasets: [{
        data: values,
        backgroundColor: colors.slice(0, labels.length),
        borderColor: borderColors.slice(0, labels.length),
        borderWidth: 1.5
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'bottom',
          labels: { color: '#e0e0e0', font: { family: 'Outfit', size: 11 } }
        }
      }
    }
  });
}
