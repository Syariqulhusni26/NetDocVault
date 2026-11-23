/**
 * NetDocVault - Charts and Data Visualization
 * Pure local Chart.js integration with Ember theme support
 */

let activityChartInstance = null;

function initActivityBarChart() {
  const canvas = document.getElementById('activityChartCanvas');
  if (!canvas || typeof Chart === 'undefined') return;

  const rawData = canvas.getAttribute('data-chart');
  let initialData = [];
  try {
    initialData = JSON.parse(rawData);
  } catch (e) {
    initialData = [];
  }

  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  const textColor = isDark ? '#8D93B0' : '#7C8199';
  const gridColor = isDark ? 'rgba(255, 255, 255, 0.05)' : 'rgba(10, 26, 140, 0.05)';
  const activeBarColor = isDark ? '#FF4A5C' : '#E8283C';
  const inactiveBarColor = isDark ? 'rgba(76, 99, 240, 0.25)' : 'rgba(10, 26, 140, 0.12)';
  const hoverBarColor = isDark ? '#E63548' : '#C81E31';

  const labels = initialData.map(d => d.date);
  const values = initialData.map(d => d.count);

  // Highlighting: last bar in BNCT Red accent, others in soft navy
  const bgColors = values.map((val, idx) => {
    return idx === values.length - 1 ? activeBarColor : inactiveBarColor;
  });

  const hoverColors = values.map(() => hoverBarColor);

  const config = {
    type: 'bar',
    data: {
      labels: labels,
      datasets: [{
        label: window.t ? window.t('chart.updates') : 'Update Dokumen',
        data: values,
        backgroundColor: bgColors,
        hoverBackgroundColor: hoverColors,
        borderRadius: 8,
        borderSkipped: false,
        barPercentage: 0.55
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: isDark ? '#17171B' : '#FFFFFF',
          titleColor: isDark ? '#FFFFFF' : '#16161A',
          bodyColor: isDark ? '#8E8E98' : '#585862',
          borderColor: isDark ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.08)',
          borderWidth: 1,
          padding: 12,
          cornerRadius: 12,
          displayColors: false,
          callbacks: {
            label: (ctx) => {
              const isEn = window.I18N && window.I18N.isEnglish();
              const count = ctx.parsed.y;
              if (isEn) {
                return count === 1 ? '1 document updated' : `${count} documents updated`;
              }
              return `${count} dokumen diupdate`;
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: {
            color: textColor,
            font: { family: 'Outfit', size: 11, weight: '500' },
            maxTicksLimit: window.innerWidth < 640 ? 5 : 12,
            maxRotation: 0,
            autoSkip: true
          }
        },
        y: {
          beginAtZero: true,
          grid: { color: gridColor },
          ticks: {
            color: textColor,
            font: { family: 'Outfit', size: 11 },
            stepSize: 1,
            precision: 0
          }
        }
      }
    }
  };

  activityChartInstance = new Chart(canvas, config);

  // ResizeObserver for clean responsive chart reflow
  const chartParent = canvas.parentElement;
  if (chartParent && window.ResizeObserver) {
    const ro = new ResizeObserver(() => {
      if (activityChartInstance) {
        const isNarrow = window.innerWidth < 640;
        activityChartInstance.options.scales.x.ticks.maxTicksLimit = isNarrow ? 5 : 12;
        activityChartInstance.resize();
      }
    });
    ro.observe(chartParent);
  }

  // Period Selector Buttons (7d, 30d, 90d)
  document.querySelectorAll('[data-chart-period]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('[data-chart-period]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');

      const period = btn.getAttribute('data-chart-period');
      fetch(`/api/chart-data?period=${period}`)
        .then(r => r.json())
        .then(res => {
          if (res.status === 'success' && activityChartInstance) {
            const isDarkNow = document.documentElement.getAttribute('data-theme') === 'dark';
            const activeColor = isDarkNow ? '#FF4A5C' : '#E8283C';
            const inactiveColor = isDarkNow ? 'rgba(76, 99, 240, 0.25)' : 'rgba(10, 26, 140, 0.12)';
            const newLabels = res.data.map(d => d.date);
            const newValues = res.data.map(d => d.count);
            const newBg = newValues.map((v, i) =>
              i === newValues.length - 1 ? activeColor : inactiveColor
            );

            activityChartInstance.data.labels = newLabels;
            activityChartInstance.data.datasets[0].data = newValues;
            activityChartInstance.data.datasets[0].backgroundColor = newBg;
            activityChartInstance.update();
          }
        })
        .catch(() => {});
    });
  });
}

// Re-render chart colors on theme switch
window.onThemeChanged = function (theme) {
  if (activityChartInstance) {
    const isDark = theme === 'dark';
    const textColor = isDark ? '#8D93B0' : '#7C8199';
    const gridColor = isDark ? 'rgba(255, 255, 255, 0.05)' : 'rgba(10, 26, 140, 0.05)';
    const activeColor = isDark ? '#FF4A5C' : '#E8283C';
    const inactiveColor = isDark ? 'rgba(76, 99, 240, 0.25)' : 'rgba(10, 26, 140, 0.12)';

    activityChartInstance.options.scales.x.ticks.color = textColor;
    activityChartInstance.options.scales.y.ticks.color = textColor;
    activityChartInstance.options.scales.y.grid.color = gridColor;

    const dataLen = activityChartInstance.data.datasets[0].data.length;
    activityChartInstance.data.datasets[0].backgroundColor = activityChartInstance.data.datasets[0].data.map((v, i) =>
      i === dataLen - 1 ? activeColor : inactiveColor
    );

    activityChartInstance.update();
  }
};

document.addEventListener('DOMContentLoaded', () => {
  initActivityBarChart();
});
