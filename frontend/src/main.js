import { createApp } from 'vue'
import {
  ElAlert, ElButton, ElCard, ElCheckbox, ElContainer, ElDialog, ElDivider,
  ElDrawer, ElEmpty, ElForm, ElFormItem, ElHeader, ElIcon, ElInput, ElLoading,
  ElMain, ElOption, ElRadioButton, ElRadioGroup, ElSelect, ElTabPane,
  ElTabs, ElTag
} from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import './style.css'

const app = createApp(App)
const components = [
  ElAlert, ElButton, ElCard, ElCheckbox, ElContainer, ElDialog, ElDivider,
  ElDrawer, ElEmpty, ElForm, ElFormItem, ElHeader, ElIcon, ElInput, ElMain,
  ElOption, ElRadioButton, ElRadioGroup, ElSelect, ElTabPane, ElTabs, ElTag
]
for (const component of components) app.component(component.name, component)
app.use(ElLoading)
app.use(router)
app.mount('#app')
