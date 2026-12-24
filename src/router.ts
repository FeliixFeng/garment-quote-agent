import { createRouter, createWebHistory } from 'vue-router'
import ChatPage from './ChatPage.vue'
import HistoryPage from './HistoryPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'consult', component: ChatPage },
    { path: '/history', name: 'history', component: HistoryPage },
    { path: '/history/:id(\\d+)', name: 'history-detail', component: HistoryPage },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0, behavior: 'smooth' }),
})
