import { createRouter, createWebHistory } from 'vue-router'
import HomePage from './HomePage.vue'
import ChatPage from './ChatPage.vue'
import HistoryPage from './HistoryPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: HomePage },
    { path: '/consult', name: 'consult', component: ChatPage },
    { path: '/history', name: 'history', component: HistoryPage },
    { path: '/history/:id([0-9a-fA-F]+)', name: 'history-detail', component: HistoryPage },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0, behavior: 'smooth' }),
})
