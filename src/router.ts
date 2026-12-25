import { createRouter, createWebHistory } from 'vue-router'
import WorkbenchPage from './WorkbenchPage.vue'
import CasesPage from './CasesPage.vue'
import RulesPage from './RulesPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: WorkbenchPage },
    { path: '/case/:id', name: 'case', component: WorkbenchPage },
    { path: '/cases', name: 'cases', component: CasesPage },
    { path: '/rules', name: 'rules', component: RulesPage },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior(to, _from, saved) {
    if (saved) return saved
    if (to.hash) return { el: to.hash, top: 96 }
    return { top: 0 }
  },
})
