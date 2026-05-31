<template>
  <div class="dynamic-background" :class="variant" aria-hidden="true">
    <img
      v-for="(slide, index) in slides"
      :key="slide.src"
      :src="slide.src"
      :alt="slide.alt"
      class="background-image"
      :class="{ active: index === activeIndex }"
      decoding="async"
      @load="markLoaded(index)"
    />
    <div class="background-color-shift" />
    <div class="background-wash" />
    <div class="background-rhythm" />
    <div class="background-grain" />
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import sunriseValley from '@/assets/backgrounds/sunrise-valley.svg'
import coastRoad from '@/assets/backgrounds/coast-road.svg'
import nightMarket from '@/assets/backgrounds/night-market.svg'
import forestRiver from '@/assets/backgrounds/forest-river.svg'

withDefaults(defineProps<{ variant?: 'home' | 'result' }>(), {
  variant: 'home'
})

const slides = [
  { src: sunriseValley, alt: 'Sunrise valley' },
  { src: coastRoad, alt: 'Coast road' },
  { src: nightMarket, alt: 'Night market' },
  { src: forestRiver, alt: 'Forest river' }
]

const activeIndex = ref(0)
const loadedState = ref(slides.map(() => false))
let timer: number | undefined

const markLoaded = (index: number) => {
  const next = [...loadedState.value]
  next[index] = true
  loadedState.value = next
}

onMounted(() => {
  timer = window.setInterval(() => {
    activeIndex.value = (activeIndex.value + 1) % slides.length
  }, 5600)
})

onBeforeUnmount(() => {
  if (timer) {
    window.clearInterval(timer)
  }
})
</script>

<style scoped>
.dynamic-background {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
  background:
    linear-gradient(135deg, #0f5132 0%, #0e7490 46%, #f97316 100%);
}

.background-image {
  position: absolute;
  inset: -5%;
  width: 110%;
  height: 110%;
  object-fit: cover;
  opacity: 0;
  filter: saturate(1.12) contrast(1.04) brightness(0.98);
  transform: scale(1.04) translate3d(0, 0, 0);
  transition:
    opacity 1500ms ease,
    transform 7200ms ease,
    filter 1500ms ease;
  will-change: opacity, transform;
}

.background-image.active {
  opacity: 1;
  filter: saturate(1.2) contrast(1.05) brightness(1.02);
  transform: scale(1.12) translate3d(-1.4%, -0.8%, 0);
}

.background-color-shift {
  position: absolute;
  inset: 0;
  opacity: 0.42;
  background:
    linear-gradient(120deg, rgba(22, 163, 74, 0.48), transparent 42%),
    linear-gradient(245deg, rgba(59, 130, 246, 0.34), transparent 48%),
    linear-gradient(0deg, rgba(249, 115, 22, 0.26), transparent 56%);
  mix-blend-mode: soft-light;
  animation: colorTide 12s ease-in-out infinite alternate;
}

.background-wash {
  position: absolute;
  inset: 0;
  background:
    linear-gradient(112deg, rgba(6, 20, 26, 0.62), rgba(22, 101, 52, 0.18) 42%, rgba(255, 247, 237, 0.32)),
    linear-gradient(180deg, rgba(8, 13, 26, 0.18), rgba(8, 13, 26, 0.58));
}

.background-rhythm {
  position: absolute;
  inset: 0;
  opacity: 0.26;
  background:
    linear-gradient(100deg, transparent 0 12%, rgba(255, 255, 255, 0.16) 12% 13%, transparent 13% 28%),
    linear-gradient(168deg, transparent 0 18%, rgba(255, 255, 255, 0.12) 18% 19%, transparent 19% 38%);
  background-size: 220px 220px, 280px 280px;
  animation: routeLines 18s linear infinite;
}

.background-grain {
  position: absolute;
  inset: 0;
  opacity: 0.32;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.08) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.08) 1px, transparent 1px);
  background-size: 52px 52px;
  mask-image: linear-gradient(180deg, rgba(0, 0, 0, 0.8), transparent);
}

.result .background-wash {
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.48), rgba(244, 251, 247, 0.74) 48%, rgba(255, 250, 242, 0.8)),
    linear-gradient(115deg, rgba(16, 185, 129, 0.16), rgba(47, 128, 237, 0.13), rgba(249, 115, 22, 0.1));
}

.result .background-image {
  filter: saturate(1.08) contrast(1.02) brightness(1.12);
}

.result .background-color-shift {
  opacity: 0.24;
}

.result .background-grain {
  opacity: 0.18;
}

@keyframes colorTide {
  from {
    transform: translate3d(-1.5%, -1%, 0) scale(1.02);
  }

  to {
    transform: translate3d(1.5%, 1%, 0) scale(1.05);
  }
}

@keyframes routeLines {
  from {
    background-position: 0 0, 0 0;
  }

  to {
    background-position: 220px 0, -280px 140px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .background-image,
  .background-color-shift,
  .background-rhythm {
    animation: none;
    transition: none;
  }
}
</style>
