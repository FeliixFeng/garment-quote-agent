<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { ArrowUpRight } from 'lucide-vue-next'

const topics = ['读懂面料', '看懂洗标', '选对衣物']
</script>

<template>
  <main class="home-landing">
    <section class="home-hero" aria-labelledby="home-title">
      <div class="hero-mark" aria-hidden="true">
        <span class="mark-orbit orbit-outer"></span>
        <span class="mark-orbit orbit-dashed"></span>
        <span class="mark-orbit orbit-inner"></span>
        <span class="mark-dot dot-top"></span>
        <span class="mark-dot dot-bottom"></span>
        <div class="mark-center">
          <span class="mark-glyph">织</span>
          <i>TEXTILE<br />INTELLIGENCE</i>
        </div>
        <span class="mark-index">01 — 03</span>
      </div>
      <div class="hero-copy">
        <div class="eyebrow hero-eyebrow"><span class="eyebrow-line"></span> CLOTHING, CONSIDERED</div>
        <h1 id="home-title">懂面料，<br class="hero-break" />也懂你的<span>选择。</span></h1>
        <p>从一张商品图、一枚洗护标，到适合你的日常。<br class="hero-sub-break" />把看不懂的服装信息，变成更笃定的选择。</p>

        <div class="hero-actions">
          <RouterLink to="/consult" class="enter-consult">
            <span>开始咨询</span>
            <span class="enter-icon" aria-hidden="true"><ArrowUpRight :size="22" :stroke-width="1.7" /></span>
          </RouterLink>
          <span class="hero-hint">从一件衣物开始，聊聊你的疑问。</span>
        </div>

        <ul class="hero-topics" aria-label="可以聊些什么">
          <li v-for="(topic, index) in topics" :key="topic"><span aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>{{ topic }}</li>
        </ul>
      </div>
    </section>
  </main>
</template>

<style src="./home-landing.css"></style>
